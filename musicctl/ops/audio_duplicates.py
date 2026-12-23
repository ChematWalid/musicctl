"""
Duplicate audio files in `Tracks/`: finding them, and merging them into the best copy.

Two files are duplicates when artist and title match (without download noise), both or
neither are live/remix/acoustic/..., and they last equally long. When Chromaprint's `fpcalc`
is installed, the audio itself must match too.
"""

from __future__ import annotations

import json
import logging
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import mutagen
from mutagen import MutagenError

from ..core import jobs
from ..core.cleaning import clean_artist, version_words
from ..core.config import MusicConfig
from ..core.manifest import load_manifest, save_manifest
from ..core.merged import record_merged, repoint, repoint_pins
from ..core.naming import AUDIO_EXTENSIONS, normalize_key, strip_noise
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..lyrics.files import sidecar, words_path
from ..lyrics.offsets import Offsets
from ..platform.files import move
from ..services.ytmusic import PushState
from ..smart.tags import Tags
from ..sync.index import load_index, save_index
from ..ui.planned import Planned, planned
from ..ui.plural import count

log = logging.getLogger("musicctl")

TRASH_DIRNAME = "trash"
MAX_SECONDS_APART = 3
# Fingerprints hold 32 bits per ~0.124 s. Unrelated audio differs in about half of them.
MAX_BIT_ERRORS = 0.2
MAX_SHIFT = 30  # ~3.7 s of extra silence at the start
MIN_OVERLAP = 40
# shortcut: rough quality per bit compared to MP3; cannot tell a re-encoded file from an original one.
CODEC_WEIGHT = {".opus": 2.0, ".m4a": 1.4, ".ogg": 1.4}


@dataclass(frozen=True)
class DuplicateGroup:
    """Copies of one recording: the file to keep, and the others (`confirmed` by fingerprint)."""

    keep: str
    others: list[str]
    confirmed: bool


@dataclass
class DuplicateReport:
    """What `find_duplicates` found.

    Attributes:
        groups: Files that can be merged.
        different_audio: `[file, file]` pairs that look equal by name but sound different.
    """

    groups: list[DuplicateGroup] = field(default_factory=list)
    different_audio: list[list[str]] = field(default_factory=list)


@dataclass
class MergeResult:
    """Outcome of `merge_duplicates`."""

    merged: dict[str, str] = field(default_factory=dict)
    playlists: list[str] = field(default_factory=list)
    trash: str = ""
    failed: list[str] = field(default_factory=list)


def _song_keys(stem: str, tags: Tags) -> set[tuple[str, str]]:
    """Every (artist, title) the file may stand for; YouTube names can start with the channel."""
    texts = [stem, tags.title] + ([f"{tags.artist} - {tags.title}"] if tags.artist and tags.title else [])
    keys = set()
    for text in texts:
        parts = text.split(" - ")
        for i in range(min(2, len(parts) - 1)):
            artist = strip_noise(clean_artist(parts[i])).split(",")[0].split("/")[0]
            title = strip_noise(" - ".join(parts[i + 1 :]))
            if normalize_key(artist) and normalize_key(title):
                keys.add((normalize_key(artist), normalize_key(title)))
    return keys


def _quality(path: Path, tags: Tags) -> tuple[bool, int, int, int, str]:
    """Sort key, best file first: lossless, bitrate in steps of 32 kbit/s, tags, short name."""
    suffix = path.suffix.lower()
    try:
        info = getattr(mutagen.File(path), "info", None)
    except (MutagenError, OSError):
        info = None
    bitrate = getattr(info, "bitrate", 0) or path.stat().st_size * 8 / max(tags.duration, 1)
    lossless = suffix in (".flac", ".wav") or getattr(info, "codec", "") == "alac"
    filled = [tags.artist, tags.title, tags.album, tags.year, tags.genre, tags.cover, sidecar(path).is_file()]
    steps = round(bitrate * CODEC_WEIGHT.get(suffix, 1.0) / 32_000)
    return not lossless, -steps, -sum(map(bool, filled)), len(path.name), path.name


class Fingerprints:
    """Compares audio with `fpcalc`, fingerprinting each file once."""

    def __init__(self) -> None:
        self.binary = shutil.which("fpcalc")
        self._known: dict[Path, list[int]] = {}

    def _of(self, path: Path) -> list[int]:
        if path not in self._known:
            cmd = [str(self.binary), "-raw", "-json", "-length", "0", str(path)]
            proc = jobs.run(cmd, capture_output=True)
            try:
                self._known[path] = json.loads(proc.stdout)["fingerprint"]
            except (ValueError, KeyError):
                log.warning("No fingerprint for %s: %s", path.name, proc.stderr.strip())
                self._known[path] = []
        return self._known[path]

    def same(self, one: Path, other: Path) -> bool:
        """Whether both files hold the same recording, allowing for some silence at the start."""
        a, b = self._of(one), self._of(other)
        return any(
            _bit_errors(a[max(shift, 0) :], b[max(-shift, 0) :]) <= MAX_BIT_ERRORS
            for shift in range(-MAX_SHIFT, MAX_SHIFT + 1)
        )


def _bit_errors(a: list[int], b: list[int]) -> float:
    length = min(len(a), len(b))
    if length < MIN_OVERLAP:
        return 1.0
    return sum((x ^ y).bit_count() for x, y in zip(a, b, strict=False)) / (32 * length)


def find_duplicates(
    tracks_dir: Path, tags: Mapping[str, Tags], progress: StepProgress = no_progress
) -> DuplicateReport:
    """Groups of duplicates among the files in `tags`, compared by sound when `fpcalc` is installed."""
    by_key: dict[tuple[str, str], list[str]] = {}
    keys, versions = {}, {}
    for name, tag in tags.items():
        if tag.duration:  # unreadable audio cannot be compared
            stem = Path(name).stem
            keys[name] = _song_keys(stem, tag)
            versions[name] = version_words(f"{stem} {tag.title} {tag.album}")
            for key in keys[name]:
                by_key.setdefault(key, []).append(name)
    suspects = {name for names in by_key.values() if len(names) > 1 for name in names}
    ranked = sorted(suspects, key=lambda n: _quality(tracks_dir / n, tags[n]))
    fingerprints = Fingerprints()
    report = DuplicateReport()
    taken: set[str] = set()
    for done, keep in enumerate(ranked, start=1):
        progress(done, len(ranked), f"Comparing {keep}")
        if keep in taken:
            continue
        taken.add(keep)
        others = []
        for name in ranked[done:]:
            if (
                name in taken
                or not keys[name] & keys[keep]
                or versions[name] != versions[keep]
                or abs(tags[name].duration - tags[keep].duration) > MAX_SECONDS_APART
            ):
                continue
            if fingerprints.binary and not fingerprints.same(tracks_dir / keep, tracks_dir / name):
                report.different_audio.append([keep, name])
                continue
            taken.add(name)
            others.append(name)
        if others:
            report.groups.append(DuplicateGroup(keep, others, bool(fingerprints.binary)))
    report.groups.sort(key=lambda g: g.keep)
    return report


def merge_changes(store: PlaylistStore, groups: list[DuplicateGroup]) -> list[Planned]:
    """What `merge_duplicates` would change."""
    merged = {name: g.keep for g in groups for name in g.others}
    playlists = [p for p in store.names() if any(e.filename in merged for e in store.load(p))]
    files = [f"{name} (stays: {kept})" for name, kept in merged.items()]
    return [
        *planned(f"move {count(len(files), 'file')} to the trash folder", files, deletes=True),
        *planned(f"use the file that stays in {count(len(playlists), 'playlist')}", playlists),
    ]


def merge_duplicates(store: PlaylistStore, groups: list[DuplicateGroup]) -> MergeResult:
    """
    Point playlists, pins and state at the kept files, then move the others to the trash.

    Files move last, so an interrupted merge leaves every playlist playable and can be repeated.
    The caller refreshes the changed playlists in the players.
    """
    cfg = store.cfg
    merged = {name: g.keep for g in groups for name in g.others}
    result = MergeResult()
    if not merged:
        return result
    record_merged(cfg.state_dir, merged)
    _copy_lyrics(cfg, merged)
    _repoint_state(cfg, merged)
    for playlist in store.names():
        entries = store.load(playlist)
        if any(e.filename in merged for e in entries):
            store.save(playlist, repoint(entries, merged))
            result.playlists.append(playlist)
    trash = cfg.state_dir / TRASH_DIRNAME / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    trash.mkdir(parents=True)
    result.trash = str(trash)
    for name, kept in merged.items():
        try:
            _discard(cfg.tracks_dir / name, trash)
        except OSError as exc:
            log.warning("Could not move %s to the trash: %s", name, exc)
            result.failed.append(name)
        else:
            result.merged[name] = kept
    return result


def _discard(path: Path, trash: Path) -> None:
    """Move `path` and its lyrics to `trash`; lyrics another audio file shares stay."""
    shared = any(
        p.stem == path.stem and p != path and p.suffix.lower() in AUDIO_EXTENSIONS
        for p in path.parent.iterdir()
    )
    move(path, trash / path.name)
    for extra in (sidecar(path), words_path(path)):
        if extra.is_file() and not shared:
            move(extra, trash / extra.name)


def _copy_lyrics(cfg: MusicConfig, merged: Mapping[str, str]) -> None:
    """Give kept files without `.lrc`/`.words.lrc` those of a duplicate, with its timing correction."""
    offsets = Offsets(cfg.state_dir)
    for name, kept in merged.items():
        old, new = cfg.tracks_dir / name, cfg.tracks_dir / kept
        if sidecar(old).is_file() and not sidecar(new).exists():
            shutil.copy2(sidecar(old), sidecar(new))
            if offset := offsets.get(str(old)):
                offsets.set(str(new), offset)
        if words_path(old).is_file() and not words_path(new).exists():
            shutil.copy2(words_path(old), words_path(new))


def _repoint_state(cfg: MusicConfig, merged: Mapping[str, str]) -> None:
    """Replace merged filenames in the pins, the sync index and the YouTube Music ids."""
    pins = load_manifest(cfg.state_dir)
    if any(pin.get("file") in merged for entries in pins.values() for pin in entries):
        pins = {playlist: repoint_pins(entries, merged) for playlist, entries in pins.items()}
        save_manifest(cfg.state_dir, pins)

    index = load_index(cfg.state_dir)
    if any(name in merged for name in index.values()):
        save_index(cfg.state_dir, {key: merged.get(name, name) for key, name in index.items()})

    push = PushState(cfg.state_dir)
    if any(name in merged for name in push.videos):
        for name, kept in merged.items():
            if name in push.videos:
                push.videos.setdefault(kept, push.videos.pop(name))
        push.save()

"""Audio tags (genre, year, artist, title, length) via mutagen, cached by file mtime."""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from time import monotonic
from typing import Any

import mutagen
from mutagen import MutagenError
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from ..core.fsutil import atomic_write_text
from ..core.lock import brief_lock
from ..core.naming import AUDIO_EXTENSIONS, is_text
from ..core.progress import StepProgress, no_progress
from ..platform.reading import read_json_if_there

log = logging.getLogger("musicctl")

CACHE_FILENAME = "tags_cache.json"
LOCK_FILENAME = "tags_cache.lock"
SAVE_SECONDS = 3.0
WITH_SLASH = {"ac/dc"}
"""
shortcut: bands whose name has a slash, alone in the tag; a list, as nothing tells them from two artists.
"""
_YEAR = re.compile(r"(\d{4})")
_NUMBER = re.compile(r"\d{1,9}")
"""The number in "3/12"."""


@dataclass(frozen=True)
class Tags:
    """
    Tag values used by smart rules ("" / 0 when absent).

    Attributes:
        artist: All of them, separated by commas.
        genre: The first one; the others are in `more_genres`.
        bitrate: Average, kbit/s.
        track: Number on the disc.
    """

    artist: str = ""
    title: str = ""
    genre: str = ""
    year: int = 0
    duration: int = 0
    album: str = ""
    cover: bool = False
    bitrate: int = 0
    disc: int = 0
    track: int = 0
    artists: tuple[str, ...] = ()
    album_artist: str = ""
    more_genres: tuple[str, ...] = ()
    mtime: float = 0.0

    @property
    def genres(self) -> tuple[str, ...]:
        """All of them."""
        return (self.genre, *self.more_genres) if self.genre else ()


def read_tags(path: Path) -> Tags:
    """Read tags from one file (empty `Tags` if mutagen cannot parse it)."""
    try:
        audio = mutagen.File(path, easy=True)
    except (MutagenError, OSError) as exc:
        log.debug("Cannot read tags of %s: %s", path.name, exc)
        audio = None
    mtime = path.stat().st_mtime
    tags = audio.tags if audio is not None and audio.tags is not None else _id3_only(path)
    if audio is None and not tags:
        return Tags(mtime=mtime)

    def first(key: str) -> str:
        values = tags.get(key) or []
        return str(values[0]).strip() if values else ""

    def number(key: str) -> int:
        found = _NUMBER.match(first(key))
        return int(found[0]) if found else 0

    genres = tuple(dict.fromkeys(filter(None, (str(v).strip() for v in tags.get("genre") or []))))
    artists = _artists([str(value) for value in tags.get("artist") or []])
    year_match = _YEAR.search(first("date") or first("originaldate"))
    return Tags(
        artist=", ".join(artists),
        title=first("title"),
        genre=genres[0] if genres else "",
        year=int(year_match.group(1)) if year_match else 0,
        duration=int(getattr(getattr(audio, "info", None), "length", 0) or 0),
        album=first("album"),
        cover=has_cover(path),
        bitrate=_bitrate(path, getattr(audio, "info", None)),
        disc=number("discnumber"),
        track=number("tracknumber"),
        artists=artists,
        album_artist=first("albumartist"),
        more_genres=genres[1:],
        mtime=mtime,
    )


def _artists(values: list[str]) -> tuple[str, ...]:
    """The artists that a file names. ID3v2.3, which spotDL writes, has several in one text: "A/B"."""
    names = [
        name.strip()
        for value in values
        for name in ([value] if value.casefold() in WITH_SLASH else value.split("/"))
    ]
    return tuple(dict.fromkeys(filter(None, names)))


def _bitrate(path: Path, info: Any) -> int:
    """Average kbit/s (from the file size for formats where mutagen does not report it)."""
    length = getattr(info, "length", 0) or 0
    bits = getattr(info, "bitrate", 0) or (path.stat().st_size * 8 / length if length else 0)
    return round(bits / 1000)


def has_cover(path: Path) -> bool:
    """Whether `path` embeds cover art (ID3 APIC, FLAC picture, Vorbis picture block or MP4 covr)."""
    try:
        if path.suffix.lower() == ".mp3":
            return bool(ID3(path).getall("APIC"))  # type: ignore[no-untyped-call]
        audio = mutagen.File(path)
    except (MutagenError, OSError):
        return False
    tags = getattr(audio, "tags", None) or {}
    return bool(getattr(audio, "pictures", None)) or "covr" in tags or "metadata_block_picture" in tags


def _id3_only(path: Path) -> Any:
    """ID3 tags of an MP3 that mutagen could not identify as audio (e.g. a truncated file)."""
    if path.suffix.lower() != ".mp3":
        return {}
    try:
        return EasyID3(path)  # type: ignore[no-untyped-call]
    except (MutagenError, OSError):
        return {}


def _has_usable_name(name: str) -> bool:
    if is_text(name):
        return True
    log.warning("Left out, since its name has characters that are damaged (rename the file): %s", ascii(name))
    return False


class TagCache:
    """
    `<state_dir>/tags_cache.json`; entries are re-read when a file's mtime changes.

    Several programs may read the library at once: `save` adds to the file what this one found out, which is what
    it has read and which files are gone since the last time.
    """

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / CACHE_FILENAME
        self.entries = self._stored()
        self._read: dict[str, Tags] = {}
        self._gone: set[str] = set()

    def _stored(self) -> dict[str, Tags]:
        """The entries of the file. Those written before a field existed are left out, and so read again."""
        try:
            stored = read_json_if_there(self.path, {})
            return {
                k: Tags(**v | {name: tuple(v[name]) for name in ("artists", "more_genres")})
                for k, v in stored.items()
                if len(v) == len(fields(Tags))
            }
        except (ValueError, TypeError, KeyError) as exc:
            log.warning("Rebuilding unreadable %s: %s", self.path, exc)
            return {}

    def get(self, path: Path, mtime: float | None = None) -> Tags:
        """Cached tags for `path`, refreshed when the file changed. `mtime` saves looking at the file."""
        cached = self.entries.get(path.name)
        if cached is not None and cached.mtime == (path.stat().st_mtime if mtime is None else mtime):
            return cached
        tags = read_tags(path)
        self.entries[path.name] = self._read[path.name] = tags
        return tags

    def scan(self, tracks_dir: Path, progress: StepProgress = no_progress) -> dict[str, Tags]:
        """
        Tags for every audio file in `tracks_dir` (drops entries for deleted files).
        A link whose file was deleted is none.

        They are saved on the way and when it is interrupted, so that the next scan reads only the rest. When
        the folder is empty, nothing is forgotten: it may be a disk that is not mounted.
        """
        files: list[tuple[str, float]] = []
        if tracks_dir.is_dir():
            with os.scandir(tracks_dir) as entries:
                audio = (e for e in entries if os.path.splitext(e.name)[1].lower() in AUDIO_EXTENSIONS)
                there = (e for e in audio if not e.is_symlink() or os.path.exists(e))
                files = [
                    (entry.name, entry.stat().st_mtime) for entry in there if _has_usable_name(entry.name)
                ]
        result: dict[str, Tags] = {}
        saved = monotonic()
        try:
            for idx, (name, mtime) in enumerate(files, start=1):
                known = self.entries.get(name)
                result[name] = tags = self.get(tracks_dir / name, mtime)
                if tags is known:
                    continue
                progress(idx, len(files), f"Reading tags: {name}")
                if monotonic() - saved >= SAVE_SECONDS:
                    self.save()
                    saved = monotonic()
            if files:
                self._gone |= set(self.entries) - set(result)
        finally:
            self.save()
        return result

    def save(self) -> None:
        """Persist when something changed, together with what other programs saved meanwhile."""
        if not self._read and not self._gone:
            return
        with brief_lock(self.path.with_name(LOCK_FILENAME)):
            kept = {name: tags for name, tags in self._stored().items() if name not in self._gone}
            self.entries = kept | self._read
            text = json.dumps({k: asdict(v) for k, v in self.entries.items()}, ensure_ascii=False)
            atomic_write_text(self.path, text)
        self._read, self._gone = {}, set()

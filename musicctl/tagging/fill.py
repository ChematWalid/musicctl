"""
`tag clean`, `tag cover` and `tag gain`: repairing the metadata of library files.

To add one, write a function taking a `TagRun` and put it in `TAGGERS`.
"""

from __future__ import annotations

import logging
import math
import os
import re
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import nullcontext
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from ..core.cleaning import clean_song
from ..core.config import MusicConfig
from ..core.copying import Stamp, stamp
from ..core.jobs import JobThreads
from ..core.jobs import run as run_process
from ..core.lock import Changing, LibraryBusyError
from ..core.naming import AUDIO_EXTENSIONS
from ..core.progress import StepProgress, no_progress
from ..core.rewriting import rewriting
from ..core.tag_writing import has_gain, open_tags, write_cover, write_fields, write_gain
from ..download.tools import find_bin
from ..errors import MusicctlError
from ..lyrics.cache import MissCache
from ..ops.library.folders import files_in
from ..sinks.http import get_bytes
from ..smart.tags import Tags, read_tags
from ..ui.plural import count
from .musicbrainz import USER_AGENT
from .releases import Releases, Song

log = logging.getLogger("musicctl")

COVER_API = "https://coverartarchive.org"
TAGGABLE = AUDIO_EXTENSIONS - {".wav"}
"""WAV has no tags that players agree on."""
SILENCE_LUFS = -70.0
"""What ebur128 reports when nothing was loud enough to measure."""
MAX_EXAMPLES = 10


@dataclass
class TagReport:
    """Outcome of a run."""

    files_considered: int = 0
    tagged: int = 0
    nothing_to_do: int = 0
    not_found: int = 0
    failed: int = 0
    examples: list[str] = field(default_factory=list)

    def summary(self, dry_run: bool) -> str:
        """One line of counts, then examples."""
        counts = (
            f"{count(self.files_considered, 'file')}: {'would tag' if dry_run else 'tagged'} {self.tagged}, "
            f"nothing to do {self.nothing_to_do}, not found {self.not_found}, failed {self.failed}"
        )
        return "\n".join([counts, *(f"  {e}" for e in self.examples)])


def _stamp(path: Path) -> Stamp | None:
    return stamp(path) if path.is_file() else None


@dataclass
class TagRun:
    """
    Files to work on, switches, and the report being filled.

    `changing` locks the library for the writing alone; without it, the caller holds the lock.
    """

    cfg: MusicConfig
    files: list[Path]
    overwrite: bool = False
    dry_run: bool = False
    progress: StepProgress = no_progress
    changing: Changing = nullcontext
    report: TagReport = field(default_factory=TagReport)
    _seen: dict[Path, Stamp | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Note how the files are before anything is read or measured."""
        self._seen = {path: _stamp(path) for path in self.files}

    def write(self, path: Path, what: str, write: Callable[[Path], None]) -> None:
        """Run `write` with a copy of `path` that then takes its place (not in dry runs), and count the result.

        A file that somebody changed since this run began stays as it is.

        Raises:
            LibraryBusyError: If somebody else holds the library too long. What was written before stays.
        """
        if not self.dry_run:
            try:
                with self.changing():
                    if _stamp(path) != self._seen.get(path):
                        raise MusicctlError("it was changed or deleted meanwhile. Run this again for it.")
                    with rewriting(path, self.cfg.playlists_dir) as copy:
                        write(copy)
            except LibraryBusyError:
                raise
            except MusicctlError as exc:
                self.fail(path, exc)
                return
        self.report.tagged += 1
        if len(self.report.examples) < MAX_EXAMPLES:
            self.report.examples.append(f"{path.stem}: {what}")

    def fail(self, path: Path, exc: MusicctlError) -> None:
        """Count and log a failure."""
        log.warning("%s: %s", path.name, exc)
        self.report.failed += 1


def _song(path: Path, tags: Tags) -> Song:
    """What to look up for `path`: its cleaned tags, else its `Artist - Title` filename."""
    artist, _sep, title = path.stem.partition(" - ")
    artist, title = clean_song(tags.artist or artist, tags.title or title)
    return Song(artist.split(",")[0].strip(), title, tags.duration, tags.album)


def _cleaned(path: Path) -> dict[str, list[str]]:
    """Artist and title values that change when download noise is removed."""
    tags = open_tags(path, easy=True)
    artists, titles = (list(tags.get(name) or []) for name in ("artist", "title"))
    if not titles:
        return {}
    named, separator, _title = path.stem.partition(" - ")
    first, title = clean_song(artists[0] if artists else "", titles[0], named if separator else "")
    new = {"artist": [first, *artists[1:]] if artists else [], "title": [title, *titles[1:]]}
    return {
        name: values for name, values in new.items() if values != {"artist": artists, "title": titles}[name]
    }


def _album_and_year(song: Song, tags: Tags, releases: Releases, misses: MissCache) -> dict[str, list[str]]:
    """The album and year `tags` lack, as far as MusicBrainz knows them."""
    if (tags.album and tags.year) or misses.recently_missed(song.key):
        return {}
    release = releases.find(song)
    found = {}
    if release and not tags.album:
        found["album"] = [release.album]
    if release and release.year and not tags.year:
        found["date"] = [str(release.year)]
    if found:
        misses.hit(song.key)
    else:
        misses.miss(song.key)
    return found


def clean(run: TagRun) -> None:
    """
    Strip download noise from artist and title; fill a missing album and year from MusicBrainz.

    A service that cannot be reached is no miss: the next run asks again.
    """
    releases = Releases(run.cfg)
    misses = MissCache(run.cfg.state_dir, "release_misses")
    try:
        for idx, path in enumerate(run.files, start=1):
            run.progress(idx, len(run.files), path.name)
            tags = read_tags(path)
            fields: dict[str, list[str]] = {}
            failed = False
            try:
                fields = _cleaned(path)
                fields |= _album_and_year(_song(path, tags), tags, releases, misses)
            except MusicctlError as exc:
                run.fail(path, exc)
                failed = True
            if fields:
                what = ", ".join(f"{name} = {'/'.join(values)}" for name, values in fields.items())
                run.write(path, what, partial(write_fields, fields=fields))
            elif not failed and tags.album and tags.year:
                run.report.nothing_to_do += 1
            elif not failed:
                run.report.not_found += 1
    finally:
        if not run.dry_run:
            misses.save()


def cover(run: TagRun) -> None:
    """Embed the front cover from the Cover Art Archive in files without one."""
    api = str(run.cfg.section("tagging").get("coverart_api", COVER_API))
    releases = Releases(run.cfg)
    misses = MissCache(run.cfg.state_dir, "cover_misses")
    try:
        for idx, path in enumerate(run.files, start=1):
            run.progress(idx, len(run.files), path.name)
            tags = read_tags(path)
            song = _song(path, tags)
            if tags.cover:
                run.report.nothing_to_do += 1
                continue
            if misses.recently_missed(song.key):
                run.report.not_found += 1
                continue
            try:
                release = releases.find(song)
                url = f"{api}/release-group/{release.group}/front-500" if release else ""
                image = get_bytes(url, {"User-Agent": USER_AGENT}) if url else None
            except MusicctlError as exc:
                run.fail(path, exc)
                continue
            if image is None or release is None:
                misses.miss(song.key)
                run.report.not_found += 1
                continue
            misses.hit(song.key)
            run.write(path, f"cover of {release.album}", partial(write_cover, image=image))
    finally:
        if not run.dry_run:
            misses.save()


def measure(ffmpeg: str, path: Path) -> tuple[float, float]:
    """
    Integrated loudness (LUFS) and sample peak (1.0 = full scale) of the first audio stream.

    Raises:
        MusicctlError: If ffmpeg cannot decode the file.
    """
    filters = "astats=measure_perchannel=none:measure_overall=Peak_level,ebur128=framelog=verbose"
    cmd = [ffmpeg, "-nostdin", "-nostats", "-hide_banner", "-i", str(path), "-map", "0:a:0"]
    proc = run_process([*cmd, "-af", filters, "-f", "null", "-"], capture_output=True, errors="replace")
    peak = re.findall(r"Peak level dB: (-?[\d.]+|-inf)", proc.stderr)
    loudness = re.findall(r"^\s+I:\s+(-?[\d.]+) LUFS", proc.stderr, re.MULTILINE)
    if proc.returncode != 0 or not peak or not loudness:
        last = proc.stderr.strip().splitlines()[-1:] or ["no output"]
        raise MusicctlError(f"ffmpeg could not measure the loudness: {last[0]}")
    return float(loudness[-1]), math.pow(10, float(peak[-1]) / 20)


def gain(run: TagRun) -> None:
    """Write ReplayGain 2 track gain and peak (Opus: R128 gain), measured by ffmpeg's ebur128 filter."""
    ffmpeg = find_bin("ffmpeg")
    todo = []
    for path in run.files:
        try:
            if has_gain(path) and not run.overwrite:
                run.report.nothing_to_do += 1
            else:
                todo.append(path)
        except MusicctlError as exc:
            run.fail(path, exc)
    if run.dry_run:
        for path in todo:
            run.write(path, "needs a gain", lambda _: None)
        return
    with JobThreads(os.cpu_count()) as pool:
        jobs: list[tuple[Path, Future[tuple[float, float]]]] = [
            (path, pool.submit(measure, ffmpeg, path)) for path in todo
        ]
        try:
            for idx, (path, job) in enumerate(jobs, start=1):
                run.progress(idx, len(jobs), path.name)
                try:
                    loudness, peak = job.result()
                except MusicctlError as exc:
                    run.fail(path, exc)
                    continue
                if loudness <= SILENCE_LUFS:
                    log.warning("%s: silent or too short, no gain written", path.name)
                    run.report.not_found += 1
                    continue
                what = f"{loudness:.1f} LUFS, peak {peak:.3f}"
                run.write(path, what, partial(write_gain, loudness=loudness, peak=peak))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)


TAGGERS: dict[str, Callable[[TagRun], None]] = {"clean": clean, "cover": cover, "gain": gain}


def library_files(cfg: MusicConfig) -> list[Path]:
    """Every audio file in `Tracks/`."""
    return files_in(cfg.tracks_dir, AUDIO_EXTENSIONS)


def fill(what: str, run: TagRun) -> TagReport:
    """Run one of `TAGGERS` over the files that can hold tags."""
    run.files = [p for p in run.files if p.suffix.lower() in TAGGABLE]
    run.report.files_considered = len(run.files)
    TAGGERS[what](run)
    return run.report

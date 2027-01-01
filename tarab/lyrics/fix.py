"""
The lyrics pipeline: small steps run per track, in order.

1. embed  - timed lyrics found only in .lrc/SYLT are written into the tag players read (USLT)
2. lines  - tracks with plain, machine-made or no lyrics get line timing from the line sources
3. words  - tracks without `.words.lrc` get word timing from the word sources

Sources come from `[lyrics] line_sources` / `word_sources` (registry names, in order).
Lookups that found nothing are remembered for 30 days. Lyrics that somebody edited or removed stay so, see `origins`.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path

from ..core.config import MusicConfig
from ..core.lock import Changing, LibraryBusyError
from ..core.naming import AUDIO_EXTENSIONS
from ..core.progress import StepProgress, no_progress
from ..errors import TarabError
from ..smart.tags import read_tags
from .cache import MissCache
from .files import embed, read, words_path, write, write_words
from .origins import Origins
from .sources import LYRIC_SOURCES, FetchedLyrics, LyricSource, TrackQuery

log = logging.getLogger("tarab")

DEFAULT_LINE_SOURCES = ("lrclib", "netease")
DEFAULT_WORD_SOURCES = ("netease",)
TO_FETCH = ("plain", "missing", "machine")
"""States in which line timing is looked for."""


@dataclass
class LyricsReport:
    """Counts per state and what a run did.

    Attributes:
        songs: File name -> the state before.
        by_hand: Songs that were left alone, since somebody edited or removed their lyrics.
    """

    states: Counter[str] = field(default_factory=Counter)
    embedded: int = 0
    fetched: int = 0
    words: int = 0
    not_found: list[str] = field(default_factory=list)
    failed: int = 0
    songs: dict[str, str] = field(default_factory=dict)
    by_hand: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FixOptions:
    """Which steps run and with which sources.

    Attributes:
        again: Also ask for what was not found in the last 30 days.
        removed_too: Also bring lyrics to a song whose lyrics were removed.
    """

    fetch_lines: bool = True
    fetch_words: bool = True
    dry_run: bool = False
    again: bool = False
    removed_too: bool = False
    line_sources: tuple[str, ...] = DEFAULT_LINE_SOURCES
    word_sources: tuple[str, ...] = DEFAULT_WORD_SOURCES

    @classmethod
    def from_config(cls, cfg: MusicConfig, **overrides: bool) -> FixOptions:
        """Sources from `[lyrics]`, switches from `overrides`."""
        section = cfg.section("lyrics")
        return cls(
            line_sources=tuple(section.get("line_sources", DEFAULT_LINE_SOURCES)),
            word_sources=tuple(section.get("word_sources", DEFAULT_WORD_SOURCES)),
            **overrides,
        )


def lyrics_after_sync(cfg: MusicConfig) -> bool:
    """`[lyrics] after_sync` (default on; the older `[tagging] auto_lyrics` is honoured too)."""
    section = cfg.section("lyrics")
    if "after_sync" in section:
        return bool(section["after_sync"])
    return bool(cfg.section("tagging").get("auto_lyrics", True))


def audio_files(tracks_dir: Path) -> list[Path]:
    """Every audio file in `tracks_dir`, sorted."""
    return (
        sorted(p for p in tracks_dir.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS)
        if tracks_dir.is_dir()
        else []
    )


def state_of(path: Path) -> str:
    """`ready` (timed LRC in the tag players read), `fixable` (timed elsewhere), `machine`, `plain` or `missing`."""
    lyrics = read(path)
    if lyrics.machine:
        return "machine"
    if lyrics.kind == "synced":
        return "ready" if lyrics.uslt_synced or path.suffix.lower() != ".mp3" else "fixable"
    return "plain" if lyrics.kind == "plain" else "missing"


def query_for(path: Path) -> TrackQuery:
    """Primary artist, title and duration from tags, else from the `Artist - Title` filename."""
    tags = read_tags(path)
    artist, _sep, title = path.stem.partition(" - ")
    primary = (tags.artist or artist).split(",")[0].split("/")[0].strip()
    return TrackQuery(primary, tags.title or title or path.stem, tags.duration)


def _ask(sources: list[LyricSource], query: TrackQuery, want_words: bool) -> FetchedLyrics:
    """First answer with the wanted timing; raises when nothing was found but a source was unreachable."""
    unreachable: list[str] = []
    for source in sources:
        try:
            found = source.fetch(query)
        except TarabError as exc:
            log.warning("%s lookup failed for %s - %s: %s", source.name, query.artist, query.title, exc)
            unreachable.append(source.name)
            continue
        except (ValueError, TypeError, LookupError, AttributeError) as exc:
            log.warning("%s gave an odd answer for %s - %s: %r", source.name, query.artist, query.title, exc)
            unreachable.append(source.name)
            continue
        if (want_words and found.words) or (not want_words and found.lines):
            return replace(found, source=source.name)
    if unreachable:
        raise TarabError(f"{', '.join(unreachable)} unavailable; will retry next run")
    return FetchedLyrics()


class Pipeline:
    """Runs the steps over many tracks, sharing caches and sources."""

    def __init__(self, cfg: MusicConfig, options: FixOptions, changing: Changing) -> None:
        self.options = options
        self.changing = changing
        self.state_dir = cfg.state_dir
        self.origins = Origins(cfg.state_dir)
        self.playlists = cfg.playlists_dir
        self.line_sources = [LYRIC_SOURCES.get(n) for n in options.line_sources]
        self.word_sources = [LYRIC_SOURCES.get(n) for n in options.word_sources]
        self.line_misses = MissCache(cfg.state_dir, "lyrics_line_misses")
        self.word_misses = MissCache(cfg.state_dir, "lyrics_word_misses")
        self.report = LyricsReport()

    def _change(self, path: Path, still_wanted: Callable[[], bool], change: Callable[[], None]) -> bool:
        """
        Do `change`, unless the song is gone or has got its lyrics since it was looked at. Returns whether it was done.

        A source may take seconds to answer, and others can change the library meanwhile.
        """
        if self.options.dry_run:
            return True
        with self.changing():
            self.origins = Origins(self.state_dir)
            if not path.is_file() or self._left_alone(path) or not still_wanted():
                return False
            change()
        return True

    def _left_alone(self, path: Path) -> bool:
        return bool(self.origins.refuses(path, asked=self.options.removed_too))

    def _write(self, path: Path, found: FetchedLyrics) -> None:
        write(path, found.lines, self.playlists)
        self.origins.note(path.name, found.source)

    def embed(self, path: Path, state: str) -> None:
        """Step 1: put timed lines where players read them."""
        if state == "fixable":
            self.report.embedded += self._change(
                path,
                lambda: state_of(path) == "fixable",
                lambda: embed(path, self.playlists),
            )

    def lines(self, path: Path, state: str) -> None:
        """Step 2: fetch line timing for plain, missing and machine-transcribed tracks."""
        if (
            state not in TO_FETCH
            or not self.options.fetch_lines
            or (self.line_misses.recently_missed(path.name) and not self.options.again)
        ):
            return
        found = _ask(self.line_sources, query_for(path), want_words=False)
        if not found.lines:
            self.line_misses.miss(path.name)
            self.report.not_found.append(path.stem)
            return
        self.line_misses.hit(path.name)
        self.report.fetched += self._change(
            path, lambda: state_of(path) in TO_FETCH, lambda: self._write(path, found)
        )

    def words(self, path: Path) -> None:
        """Step 3: fetch word timing when no `.words.lrc` exists yet."""
        if (
            not self.options.fetch_words
            or words_path(path).is_file()
            or (self.word_misses.recently_missed(path.name) and not self.options.again)
        ):
            return
        found = _ask(self.word_sources, query_for(path), want_words=True)
        if not found.words:
            self.word_misses.miss(path.name)
            return
        self.word_misses.hit(path.name)
        self.report.words += self._change(
            path, lambda: not words_path(path).is_file(), lambda: write_words(path, found.words)
        )

    def run(self, files: list[Path], progress: StepProgress = no_progress) -> LyricsReport:
        """Apply every step to every file."""
        try:
            for idx, path in enumerate(files, start=1):
                progress(idx, len(files), path.name)
                try:
                    state = state_of(path)
                    self.report.states[state] += 1
                    self.report.songs[path.name] = state
                    if self._left_alone(path):
                        self.report.by_hand.append(path.name)
                        continue
                    self.embed(path, state)
                    self.lines(path, state)
                    self.words(path)
                except LibraryBusyError:
                    raise
                except (TarabError, OSError) as exc:
                    log.warning("Lyrics for %s failed: %s", path.name, exc)
                    self.report.failed += 1
        finally:
            if not self.options.dry_run:
                self.line_misses.save()
                self.word_misses.save()
        return self.report


def fix(
    cfg: MusicConfig,
    files: list[Path],
    options: FixOptions,
    progress: StepProgress = no_progress,
    changing: Changing = nullcontext,
) -> LyricsReport:
    """
    Run the lyrics pipeline over `files`.

    `changing` locks the library for the writing alone; without it, the caller holds the lock.

    Raises:
        LibraryBusyError: If somebody else holds the library too long. What was found before stays.
    """
    return Pipeline(cfg, options, changing).run(files, progress)

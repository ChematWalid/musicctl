"""Filling the genre tag of library files from artist genres (cached per artist)."""

from __future__ import annotations

import json
import logging
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.lock import Changing, LibraryBusyError, brief_lock
from ..core.naming import AUDIO_EXTENSIONS
from ..core.progress import StepProgress, no_progress
from ..core.rewriting import rewriting
from ..core.tag_writing import write_fields
from ..errors import MusicctlError
from ..ops.library.folders import files_in
from ..platform.reading import read_json_if_there
from ..smart.tags import read_tags
from .base import GENRE_PROVIDERS, GenreProvider

log = logging.getLogger("musicctl")

MAX_GENRES = 2
"""Genres of a song when nothing else is set."""

CACHE_FILENAME = "genre_cache.json"
RETRY_UNKNOWN_AFTER = timedelta(days=30)


@dataclass
class GenreReport:
    """Outcome of a tagging run."""

    files_considered: int = 0
    tagged: int = 0
    already_tagged: int = 0
    no_genre_found: int = 0
    lookups: int = 0
    failed: int = 0
    examples: list[str] = field(default_factory=list)


type Item = dict[str, object]


def _asked(item: Item) -> list[str]:
    """The providers that gave a result."""
    return [str(p) for p in item.get("providers", ["musicbrainz"])]  # type: ignore[attr-defined]


def _when(item: Item) -> datetime:
    return datetime.fromisoformat(str(item["checked"]))


def _joined(other: Item, own: Item) -> Item:
    """One result of two runs: genres that one of them found count, else what both asked, unless it is long ago."""
    if other.get("genres") and not own["genres"]:
        return other
    if own["genres"] or _when(own) - _when(other) > RETRY_UNKNOWN_AFTER:
        return own
    return {**own, "providers": sorted({*_asked(other), *_asked(own)})}


class GenreCache:
    """
    `genre_cache.json`: artist -> {genres, checked}; empty results are retried after 30 days.

    Several runs may note at the same time.
    """

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / CACHE_FILENAME
        self.items = self._stored()
        self._looked_up: set[str] = set()

    def _stored(self) -> dict[str, Item]:
        try:
            return dict(read_json_if_there(self.path, {}))
        except ValueError as exc:
            log.warning("Rebuilding unreadable %s: %s", self.path, exc)
            return {}

    def tried(self, artist: str) -> list[str]:
        """Providers already asked about `artist` (none when unknown)."""
        item = self.items.get(artist.casefold())
        return _asked(item) if item else []

    def get(self, artist: str, now: datetime, providers: list[str]) -> list[str] | None:
        """
        Cached genres, or None when a new lookup is needed: never looked up, an empty result
        older than 30 days, or an empty result obtained without one of `providers`.
        """
        item = self.items.get(artist.casefold())
        if item is None:
            return None
        genres = [str(g) for g in item.get("genres", [])]  # type: ignore[attr-defined]
        if genres:
            return genres
        stale = now - _when(item) > RETRY_UNKNOWN_AFTER
        return None if stale or not set(providers) <= set(_asked(item)) else genres

    def put(self, artist: str, genres: list[str], now: datetime, providers: list[str]) -> None:
        """Remember a lookup result and which providers produced it."""
        self._looked_up.add(artist.casefold())
        self.items[artist.casefold()] = {
            "genres": genres,
            "checked": now.isoformat(timespec="seconds"),
            "providers": providers,
        }

    def save(self) -> None:
        """Persist what was looked up here, together with what other runs saved meanwhile."""
        with brief_lock(self.path.with_suffix(".lock")):
            stored = self._stored()
            for artist in self._looked_up:
                own = self.items[artist]
                stored[artist] = _joined(stored[artist], own) if artist in stored else own
            atomic_write_text(self.path, json.dumps(stored, indent=1, ensure_ascii=False, sort_keys=True))
        self.items, self._looked_up = stored, set()


def primary_artist(path: Path) -> str:
    """First credited artist from the tags, else from the `Artist - Title` filename."""
    artist = read_tags(path).artist or path.stem.partition(" - ")[0]
    return artist.split(",")[0].split("/")[0].strip()


def _providers(cfg: MusicConfig, names: list[str]) -> list[GenreProvider]:
    """Plugins come last."""
    known = dict.fromkeys(("musicbrainz", "lastfm", *GENRE_PROVIDERS.names()))
    chosen = names or [n for n in known if GENRE_PROVIDERS.get(n).configured(cfg)]
    return [GENRE_PROVIDERS.get(n) for n in chosen]


def lookup(
    cfg: MusicConfig, providers: list[GenreProvider], artist: str, last_call: dict[str, float]
) -> list[str]:
    """
    First non-empty answer among providers, respecting each provider's rate limit.

    Raises:
        MusicctlError: If nothing was found but a provider could not be reached.
    """
    unreachable: list[str] = []
    for provider in providers:
        wait = provider.min_interval - (time.monotonic() - last_call.get(provider.name, 0.0))
        if wait > 0:
            time.sleep(wait)
        try:
            genres = provider.artist_genres(cfg, artist)
        except MusicctlError as exc:
            log.warning("%s lookup failed for %s: %s", provider.name, artist, exc)
            unreachable.append(provider.name)
            genres = []
        last_call[provider.name] = time.monotonic()
        if genres:
            return genres
    if unreachable:
        raise MusicctlError(f"{', '.join(unreachable)} unavailable for {artist}; will retry next run")
    return []


@dataclass
class _Lookups:
    """Genres of artists, from the cache or from the providers."""

    cfg: MusicConfig
    providers: list[GenreProvider]
    cache: GenreCache
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    count: int = 0
    last_call: dict[str, float] = field(default_factory=dict)
    unavailable: set[str] = field(default_factory=set)

    def genres(self, artist: str) -> list[str] | None:
        """What is known about `artist` (None: a provider could not be reached)."""
        if artist in self.unavailable:
            return None
        cached = self.cache.get(artist, self.now, [p.name for p in self.providers])
        if cached is not None:
            return cached
        fresh = self.cache.get(artist, self.now, []) is not None
        tried = set(self.cache.tried(artist)) if fresh else set()
        pending = [p for p in self.providers if p.name not in tried] or self.providers
        self.count += 1
        try:
            genres = lookup(self.cfg, pending, artist, self.last_call)
        except MusicctlError as exc:
            log.warning("%s", exc)
            self.unavailable.add(artist)
            return None
        self.cache.put(artist, genres, self.now, sorted(tried | {p.name for p in pending}))
        return genres


def _tag(
    cfg: MusicConfig, path: Path, old: str, genres: list[str], report: GenreReport, changing: Changing | None
) -> None:
    """Write `genres` (without `changing`, only count), unless the genre is not the `old` one any more."""
    if changing:
        try:
            with changing():
                if read_tags(path).genre != old:
                    report.already_tagged += 1
                    return
                with rewriting(path, cfg.playlists_dir) as copy:
                    write_fields(copy, {"genre": genres})
        except LibraryBusyError:
            raise
        except MusicctlError as exc:
            log.warning("%s", exc)
            report.failed += 1
            return
    report.tagged += 1
    if len(report.examples) < 10:
        report.examples.append(f"{path.stem}: {', '.join(genres)}")


def genres_per_song(cfg: MusicConfig) -> int:
    """`[tagging] max_genres`."""
    return int(cfg.section("tagging").get("max_genres", MAX_GENRES))


def tag_genres(
    cfg: MusicConfig,
    sources: list[str] | None = None,
    overwrite: bool = False,
    max_genres: int = MAX_GENRES,
    dry_run: bool = False,
    files: list[Path] | None = None,
    progress: StepProgress = no_progress,
    changing: Changing = nullcontext,
) -> GenreReport:
    """
    Fill missing (or all, with `overwrite`) genre tags; returns counts and a few examples.

    `changing` locks the library for the writing alone; without it, the caller holds the lock.

    Raises:
        LibraryBusyError: If somebody else holds the library too long. What was written before stays.
    """
    lookups = _Lookups(cfg, _providers(cfg, sources or []), GenreCache(cfg.state_dir))
    report = GenreReport()
    targets = files if files is not None else files_in(cfg.tracks_dir, AUDIO_EXTENSIONS)
    try:
        for idx, path in enumerate(targets, start=1):
            progress(idx, len(targets), path.name)
            report.files_considered += 1
            old = read_tags(path).genre
            if old and not overwrite:
                report.already_tagged += 1
                continue
            genres = lookups.genres(primary_artist(path))
            if genres is None:
                report.failed += 1
            elif not genres:
                report.no_genre_found += 1
            else:
                names = [g.title() for g in genres[:max_genres]]
                _tag(cfg, path, old, names, report, None if dry_run else changing)
    finally:
        report.lookups = lookups.count
        lookups.cache.save()
    return report

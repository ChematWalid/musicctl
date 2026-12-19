"""Filling the genre tag of library files from artist genres (cached per artist)."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import mutagen
from mutagen import MutagenError
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3NoHeaderError

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.naming import AUDIO_EXTENSIONS
from ..core.progress import StepProgress, no_progress
from ..errors import MusicctlError
from ..smart.tags import read_tags
from .base import GENRE_PROVIDERS, GenreProvider

log = logging.getLogger("musicctl")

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


class GenreCache:
    """`genre_cache.json`: artist -> {genres, checked}; empty results are retried after 30 days."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / CACHE_FILENAME
        self.items: dict[str, dict[str, object]] = {}
        if self.path.is_file():
            try:
                self.items = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                log.warning("Rebuilding unreadable %s: %s", self.path, exc)

    def tried(self, artist: str) -> list[str]:
        """Providers already asked about `artist` (none when unknown)."""
        item = self.items.get(artist.casefold())
        return [str(p) for p in item.get("providers", ["musicbrainz"])] if item else []  # type: ignore[attr-defined]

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
        tried = {str(p) for p in item.get("providers", ["musicbrainz"])}  # type: ignore[attr-defined]
        stale = now - datetime.fromisoformat(str(item["checked"])) > RETRY_UNKNOWN_AFTER
        return None if stale or not set(providers) <= tried else genres

    def put(self, artist: str, genres: list[str], now: datetime, providers: list[str]) -> None:
        """Remember a lookup result and which providers produced it."""
        self.items[artist.casefold()] = {
            "genres": genres,
            "checked": now.isoformat(timespec="seconds"),
            "providers": providers,
        }

    def save(self) -> None:
        """Persist the cache."""
        atomic_write_text(self.path, json.dumps(self.items, indent=1, ensure_ascii=False, sort_keys=True))


def primary_artist(path: Path) -> str:
    """First credited artist from the tags, else from the `Artist - Title` filename."""
    artist = read_tags(path).artist or path.stem.partition(" - ")[0]
    return artist.split(",")[0].split("/")[0].strip()


def write_genres(path: Path, genres: list[str]) -> None:
    """Set the genre tag in place (the inode is kept, so playlist hardlinks stay valid)."""
    try:
        if path.suffix.lower() == ".mp3":
            _write_id3_genres(path, genres)
            return
        audio = mutagen.File(path, easy=True)
        if audio is None:
            raise MusicctlError(f"Unsupported audio file: {path.name}")
        if audio.tags is None:
            audio.add_tags()
        audio["genre"] = genres
        audio.save()
    except MutagenError as exc:
        raise MusicctlError(f"Cannot write tags to {path.name}: {exc}") from exc


def _write_id3_genres(path: Path, genres: list[str]) -> None:
    """MP3: edit the ID3 tag directly (works even when mutagen cannot parse the audio frames)."""
    try:
        tags = EasyID3(path)  # type: ignore[no-untyped-call]
    except ID3NoHeaderError:
        tags = EasyID3()  # type: ignore[no-untyped-call]
    tags["genre"] = genres
    tags.save(path)


def _providers(cfg: MusicConfig, names: list[str]) -> list[GenreProvider]:
    known = dict.fromkeys(("musicbrainz", "lastfm", *GENRE_PROVIDERS.names()))  # plugins come last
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


def tag_genres(
    cfg: MusicConfig,
    sources: list[str] | None = None,
    overwrite: bool = False,
    max_genres: int = 2,
    dry_run: bool = False,
    files: list[Path] | None = None,
    progress: StepProgress = no_progress,
) -> GenreReport:
    """Fill missing (or all, with `overwrite`) genre tags; returns counts and a few examples."""
    providers = _providers(cfg, sources or [])
    cache = GenreCache(cfg.state_dir)
    now = datetime.now(UTC)
    report = GenreReport()
    targets = (
        files
        if files is not None
        else sorted(p for p in cfg.tracks_dir.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS)
    )
    last_call: dict[str, float] = {}
    unavailable: set[str] = set()
    try:
        for idx, path in enumerate(targets, start=1):
            progress(idx, len(targets), path.name)
            report.files_considered += 1
            if read_tags(path).genre and not overwrite:
                report.already_tagged += 1
                continue
            artist = primary_artist(path)
            if artist in unavailable:
                report.failed += 1
                continue
            provider_names = [p.name for p in providers]
            genres = cache.get(artist, now, provider_names)
            if genres is None:
                tried = set(cache.tried(artist)) if cache.get(artist, now, []) is not None else set()
                pending = [p for p in providers if p.name not in tried] or providers
                report.lookups += 1
                try:
                    genres = lookup(cfg, pending, artist, last_call)
                except MusicctlError as exc:
                    log.warning("%s", exc)
                    unavailable.add(artist)
                    report.failed += 1
                    continue
                cache.put(artist, genres, now, sorted(tried | {p.name for p in pending}))
            if not genres:
                report.no_genre_found += 1
                continue
            chosen = [g.title() for g in genres[:max_genres]]
            if len(report.examples) < 10:
                report.examples.append(f"{path.stem}: {', '.join(chosen)}")
            if not dry_run:
                try:
                    write_genres(path, chosen)
                except MusicctlError as exc:
                    log.warning("%s", exc)
                    report.failed += 1
                    continue
            report.tagged += 1
    finally:
        cache.save()
    return report

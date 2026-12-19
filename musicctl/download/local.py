"""Reuse of files already present in `Tracks/`."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from ..core.naming import AUDIO_EXTENSIONS, normalize_key, strip_noise


def _is_track(stem: str, artist_key: str, title_key: str) -> bool:
    """Whether `stem` names the track: the artist appears and the whole title matches."""
    stem_key = normalize_key(stem)
    if artist_key not in stem_key:
        return False
    parts = stem.split(" - ")
    if len(parts) == 1:  # no `Artist - Title` structure to compare against
        return title_key in stem_key
    titles = (" - ".join(parts[i:]) for i in range(1, len(parts)))
    return any(normalize_key(strip_noise(t)) == title_key for t in titles)


def find_existing_in_tracks(
    tracks_dir: Path, artist: str = "", title: str = "", merged: Mapping[str, str] | None = None
) -> Path | None:
    """Audio file in `tracks_dir` for `artist` and `title`, also by the names `merged` into it."""
    if not tracks_dir.is_dir():
        return None
    if found := find_track(tracks_dir.iterdir(), artist, title):
        return found
    old = find_track(map(Path, merged or {}), artist, title)
    return tracks_dir / merged[old.name] if merged and old else None


def find_track(paths: Iterable[Path], artist: str, title: str) -> Path | None:
    """First audio file of `paths` named like `artist` and `title` (None without a title)."""
    title_key = normalize_key(strip_noise(title))
    if not title_key:
        return None
    artist_key = normalize_key(artist)
    for entry in paths:
        if entry.suffix.lower() in AUDIO_EXTENSIONS and _is_track(entry.stem, artist_key, title_key):
            return entry
    return None

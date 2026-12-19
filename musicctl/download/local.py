"""Reuse of files already present in `Tracks/`."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from ..core.naming import AUDIO_EXTENSIONS, normalize_key, strip_noise

_CREDITS = re.compile(r"\s*[,&/;]\s*|\s+(?:feat\.?|ft\.?|featuring|x|and|with|vs\.?)\s+", re.IGNORECASE)
_FEATURED = re.compile(r"\b(?:feat|ft|featuring)\b\.?\s+([^()\[\]]+)", re.IGNORECASE)


def _artist_key(name: str) -> str:
    """Comparison key of one artist; names without letters ("!!!") compare as written."""
    name = re.sub(r"^the\s+", "", name.strip(), flags=re.IGNORECASE)
    return normalize_key(name) or name


def _credits(names: str) -> set[str]:
    """Keys of the artists in `names` ("A, B & C")."""
    return {_artist_key(n) for n in _CREDITS.split(names) if n.strip()}


def is_track(stem: str, artist: str, title: str) -> bool:
    """Whether `stem` names the track: `artist` is one of its artists and the whole title matches."""
    title_key = normalize_key(strip_noise(title))
    parts = stem.split(" - ")
    if len(parts) == 1:  # no `Artist - Title` structure to compare against
        return normalize_key(artist) in normalize_key(stem) and title_key in normalize_key(stem)
    for i in range(1, len(parts)):
        if normalize_key(strip_noise(" - ".join(parts[i:]))) == title_key:
            # Whole names too: "AC/DC" and "Florence and the Machine" are one artist.
            names = [*parts[:i], *_FEATURED.findall(stem)]
            credited = {key for n in names for key in (_artist_key(n), *_credits(n))}
            return not artist or _artist_key(artist) in credited or _credits(artist) <= credited
    return False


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
    if not normalize_key(title):
        return None
    for entry in paths:
        if entry.suffix.lower() in AUDIO_EXTENSIONS and is_track(entry.stem, artist, title):
            return entry
    return None

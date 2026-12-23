"""Reuse of files already present in `Tracks/`."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path

from ..core.naming import AUDIO_EXTENSIONS, KEPT_KEYS, normalize_key, strip_noise

_CREDITS = re.compile(r"\s*[,&/;]\s*|\s+(?:feat\.?|ft\.?|featuring|x|and|with|vs\.?)\s+", re.IGNORECASE)
_FEATURED = re.compile(r"\b(?:feat|ft|featuring)\b\.?\s+([^()\[\]]+)", re.IGNORECASE)


def _artist_key(name: str) -> str:
    """Comparison key of one artist; names without letters ("!!!") compare as written."""
    name = re.sub(r"^the\s+", "", name.strip(), flags=re.IGNORECASE)
    return normalize_key(name) or name


def _credits(names: str) -> set[str]:
    """Keys of the artists in `names` ("A, B & C")."""
    return {_artist_key(n) for n in _CREDITS.split(names) if n.strip()}


def _title_key(title: str) -> str:
    return normalize_key(strip_noise(title))


@lru_cache(maxsize=KEPT_KEYS)
def _titles(stem: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Each way to read `Artist - Title`: the key of the title, and the names before it. None without a ` - `."""
    parts = tuple(stem.split(" - "))
    return tuple((_title_key(" - ".join(parts[i:])), parts[:i]) for i in range(1, len(parts)))


def is_track(stem: str, artist: str, title: str) -> bool:
    """
    Whether `stem` names the track: `artist` is one of its artists and the whole title matches.

    A name without " - " tells no artist to compare. Whole names count too: "AC/DC" and "Florence and the
    Machine" are one artist.
    """
    title_key = _title_key(title)
    if " - " not in stem:
        return normalize_key(artist) in normalize_key(stem) and title_key in normalize_key(stem)
    for key, before in _titles(stem):
        if key == title_key:
            names = [*before, *_FEATURED.findall(stem)]
            credited = {key for n in names for key in (_artist_key(n), *_credits(n))}
            return not artist or _artist_key(artist) in credited or _credits(artist) <= credited
    return False


class TrackIndex:
    """Finds many songs among the files of a library, which are looked at once."""

    def __init__(self, names: Iterable[str], merged: Mapping[str, str] | None = None) -> None:
        """`merged` are the files that others took the place of."""
        self._merged = merged or {}
        self._by_title: dict[str, list[str]] = {}
        self._without: list[str] = []
        for name in (*names, *self._merged):
            stem, _, suffix = name.rpartition(".")
            if f".{suffix.lower()}" not in AUDIO_EXTENSIONS:
                continue
            for key in {key for key, _ in _titles(stem)}:
                self._by_title.setdefault(key, []).append(name)
            if " - " not in stem:
                self._without.append(name)

    def find(self, artist: str, title: str) -> str | None:
        """The file of the first of several artists with this title, as `find_existing_in_tracks` finds it."""
        if not normalize_key(title):
            return None
        first = artist.split(",")[0].strip()
        named = (*self._by_title.get(_title_key(title), ()), *self._without)
        found = next((name for name in named if is_track(name.rpartition(".")[0], first, title)), None)
        return self._merged.get(found, found) if found else None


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

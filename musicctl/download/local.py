"""Reuse of files already present in `Tracks/`."""

from __future__ import annotations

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


def find_existing_in_tracks(tracks_dir: Path, artist: str = "", title: str = "") -> Path | None:
    """Audio file in `tracks_dir` for `artist` and `title` (None without a title)."""
    title_key = normalize_key(strip_noise(title))
    if not tracks_dir.is_dir() or not title_key:
        return None
    artist_key = normalize_key(artist)
    for entry in tracks_dir.iterdir():
        if entry.suffix.lower() in AUDIO_EXTENSIONS and _is_track(entry.stem, artist_key, title_key):
            return entry
    return None

"""Reuse of files already present in `Tracks/`."""

from __future__ import annotations

from pathlib import Path

from ..core.naming import AUDIO_EXTENSIONS, normalize_key


def find_existing_in_tracks(tracks_dir: Path, artist: str = "", title: str = "") -> Path | None:
    """Check if a matching audio file already exists in `tracks_dir`."""
    if not tracks_dir.is_dir() or (not artist and not title):
        return None
    a_key = normalize_key(artist)
    t_key = normalize_key(title)
    for entry in tracks_dir.iterdir():
        if not entry.is_file() or entry.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        stem_norm = normalize_key(entry.stem)
        if t_key and t_key not in stem_norm:
            continue
        if a_key and a_key not in stem_norm:
            continue
        return entry
    return None

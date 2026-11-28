"""Matching remote tracks to files already in `Tracks/`."""

from __future__ import annotations

import logging
from pathlib import Path

from ..core.naming import AUDIO_EXTENSIONS, normalize_key
from ..sources.base import RemoteTrack

log = logging.getLogger("musicctl")


def scan_tracks(tracks_dir: Path) -> dict[str, Path]:
    """Map `normalize_key(stem)` -> audio file for everything in `tracks_dir`."""
    if not tracks_dir.is_dir():
        return {}
    return {
        normalize_key(p.stem): p
        for p in tracks_dir.iterdir()
        if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
    }


def matches(track: RemoteTrack, stem: str) -> bool:
    """Whether `stem` contains both the track's title and primary artist (normalised)."""
    stem_key = normalize_key(stem)
    title_key = normalize_key(track.title)
    artist_key = normalize_key(track.primary_artist)
    if title_key and title_key not in stem_key:
        return False
    if artist_key and artist_key not in stem_key:
        return False
    return bool(title_key or artist_key)


def find_existing(
    track: RemoteTrack, index: dict[str, str], tracks_dir: Path, disk: dict[str, Path]
) -> Path | None:
    """
    File for `track`: a verified index hit, else an exact normalised-name match on disk.

    Updates `index` in place (evicts stale hits, records new matches).
    """
    if track.source_id and track.source_id in index:
        candidate = tracks_dir / index[track.source_id]
        if candidate.is_file():
            if matches(track, candidate.stem):
                return candidate
            log.debug("Evicting mismatched index entry %s -> %s", track.source_id, candidate.name)
            index.pop(track.source_id, None)

    found = disk.get(normalize_key(track.expected_stem))
    if found is not None and track.source_id:
        index[track.source_id] = found.name
    return found

"""Matching remote tracks to files already in `Tracks/`."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from ..core.naming import AUDIO_EXTENSIONS, normalize_key, sanitize_filename
from ..download.local import TrackIndex, is_track
from ..sources.base import RemoteTrack

log = logging.getLogger("musicctl")

NONE_MERGED: Mapping[str, str] = MappingProxyType({})


@dataclass(frozen=True)
class Disk:
    """
    The songs in `Tracks/`, which are looked at once.

    Attributes:
        by_name: Every file by the key of its name, also by the names `merged` into it.
        songs: The same files, for names that are written in another way.
    """

    folder: Path
    by_name: dict[str, Path]
    songs: TrackIndex

    def find(self, track: RemoteTrack) -> Path | None:
        """The file with exactly this name, else one that `is_track`."""
        if exact := self.by_name.get(_name_key(track.expected_stem)):
            return exact
        name = self.songs.find(track.primary_artist, track.title)
        return self.folder / name if name else None


def _name_key(stem: str) -> str:
    """For a title without letters ("!!!"), the name as it is written."""
    title = stem.partition(" - ")[2] or stem
    return normalize_key(stem) if normalize_key(title) else sanitize_filename(stem).casefold()


def scan_tracks(tracks_dir: Path, merged: Mapping[str, str] = NONE_MERGED) -> Disk:
    """What is in `tracks_dir` now."""
    there = tracks_dir.iterdir() if tracks_dir.is_dir() else ()
    files = [path for path in there if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS]
    aliases = {_name_key(Path(old).stem): tracks_dir / kept for old, kept in merged.items()}
    by_name = aliases | {_name_key(path.stem): path for path in files}
    return Disk(tracks_dir, by_name, TrackIndex([path.name for path in files], merged))


def matches(track: RemoteTrack, stem: str) -> bool:
    """Whether `stem` names the track (same title, by its primary artist), however the downloader wrote it."""
    return bool(track.title or track.primary_artist) and is_track(stem, track.primary_artist, track.title)


def find_existing(
    track: RemoteTrack,
    index: dict[str, str],
    tracks_dir: Path,
    disk: Disk,
    merged: Mapping[str, str] = NONE_MERGED,
) -> Path | None:
    """
    File for `track`: a verified index hit, else what `Disk.find` finds.
    A file also answers to the names of the duplicates `merged` into it.

    Updates `index` in place (evicts stale hits, records new matches).
    """
    if track.source_id and track.source_id in index:
        candidate = tracks_dir / index[track.source_id]
        if candidate.is_file():
            names = [candidate.name, *(old for old, kept in merged.items() if kept == candidate.name)]
            if any(matches(track, Path(name).stem) for name in names):
                return candidate
            log.debug("Evicting mismatched index entry %s -> %s", track.source_id, candidate.name)
            index.pop(track.source_id, None)

    found = disk.find(track)
    if found is not None and track.source_id:
        index[track.source_id] = found.name
    return found

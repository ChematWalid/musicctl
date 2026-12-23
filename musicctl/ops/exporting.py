"""Turning a stored playlist into interchange tracks with absolute or relative locations."""

from __future__ import annotations

import os
from pathlib import Path

from ..core.fsutil import relative_path
from ..core.store import PlaylistStore
from ..formats.base import TrackRef


def export_tracks(store: PlaylistStore, name: str, relative_to: Path | None = None) -> list[TrackRef]:
    """
    Tracks of the resolved playlist `name`.

    Args:
        relative_to: Write locations relative to this directory (where the exported file
            will live); `None` writes absolute paths.
    """
    tracks = []
    for entry in store.load_required(name):
        absolute = os.path.normpath(store.root / entry.path_str)
        location = relative_path(absolute, relative_to) if relative_to is not None else absolute
        tracks.append(TrackRef.from_label(entry.label, location, entry.duration))
    return tracks

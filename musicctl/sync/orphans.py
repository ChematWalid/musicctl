"""Audio files that no playlist uses."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..core.manifest import load_manifest
from ..core.naming import AUDIO_EXTENSIONS
from ..core.store import PlaylistStore


def used_files(store: PlaylistStore, after: Mapping[str, set[str] | None]) -> set[str]:
    """
    Files that a playlist lists, or that are pinned in one that was deleted.

    An existing playlist already lists its pins.

    Args:
        after: The files of the playlists that a dry run would have changed (None: it would be deleted).
    """
    lists = {
        n: after[n] if n in after else {e.filename for e in store.load(n)} for n in {*store.names(), *after}
    }
    names = {name for name, files in lists.items() if files is not None}
    used = {file for files in lists.values() for file in files or ()}
    for name, pins in load_manifest(store.cfg.state_dir).items():
        if name not in names:
            used |= {str(pin.get("file")) for pin in pins}
    return used


def orphans(tracks_dir: Path, used: set[str]) -> list[Path]:
    """The audio files in `tracks_dir` that are not `used`."""
    return [
        path
        for path in (sorted(tracks_dir.iterdir()) if tracks_dir.is_dir() else [])
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS and path.name not in used
    ]

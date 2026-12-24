"""Go on without a damaged file of the state folder: it is kept beside the new one."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..core.damaged import DamagedFileError
from ..core.favourites import load_favourites
from ..core.manifest import load_manifest, manifest_path, save_manifest
from ..core.merged import load_merged
from ..core.snapshots import Snapshots
from ..core.stamps import new_stamp
from ..core.store import PlaylistStore
from ..platform.files import read_bytes, replace
from ..platform.writing import atomic_write_bytes
from ..services import daily_runs

READERS: tuple[Callable[[Path], object], ...] = (
    load_manifest,
    load_favourites,
    load_merged,
    daily_runs.read,
)
"""Each raises `DamagedFileError` for its file. That of the scrobbles is not here: without it all plays are sent again."""


def damaged(state_dir: Path) -> list[DamagedFileError]:
    """What is wrong with each file that is damaged."""
    found = []
    for read in READERS:
        try:
            read(state_dir)
        except DamagedFileError as exc:
            found.append(exc)
    return found


def set_aside(store: PlaylistStore, files: list[DamagedFileError]) -> dict[Path, Path]:
    """Put these files beside themselves, and return where they are. The pins come back from the snapshots."""
    stamp, moved = new_stamp(()), {}
    for file in files:
        aside = file.path.with_name(f"{file.path.name}.damaged-{stamp}")
        if file.path == manifest_path(store.cfg.state_dir):
            atomic_write_bytes(aside, read_bytes(file.path), lasting=True)
            save_manifest(store.cfg.state_dir, _pins_of_snapshots(store))
        else:
            replace(file.path, aside)
        moved[file.path] = aside
    return moved


def _pins_of_snapshots(store: PlaylistStore) -> dict[str, list[dict[str, Any]]]:
    snapshots = Snapshots(store.cfg.state_dir)
    pins = {name: _newest_pins(snapshots, name) for name in store.names()}
    return {name: rows for name, rows in pins.items() if rows}


def _newest_pins(snapshots: Snapshots, playlist: str) -> list[dict[str, Any]]:
    """Those before the last change of `playlist`, or an earlier one when that snapshot is damaged too."""
    for snapshot in reversed(snapshots.list(playlist)):
        try:
            rows = snapshots.pins(snapshot)
        except (ValueError, TypeError):
            continue
        if rows is not None:
            return rows
    return []

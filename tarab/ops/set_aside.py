"""Go on without a damaged file of the state folder: it is kept beside the new one."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from itertools import zip_longest
from pathlib import Path
from typing import Any

from ..core.daily_names import is_daily
from ..core.damaged import DamagedFileError
from ..core.favourites import load_favourites
from ..core.manifest import load_manifest, manifest_path, pin_row, save_manifest
from ..core.merged import load_merged
from ..core.models import PlaylistEntry
from ..core.playlist_covers import load_images
from ..core.snapshots import Snapshots
from ..core.stamps import new_stamp
from ..core.store import PlaylistStore
from ..lyrics.origins import load_origins
from ..platform.files import read_bytes, replace
from ..platform.reading import read_if_there
from ..platform.writing import atomic_write_bytes
from ..services import daily_runs
from ..services.suggestions import load_unwanted
from ..sync.orphans import orphans

READERS: tuple[Callable[[Path], object], ...] = (
    load_manifest,
    load_favourites,
    load_merged,
    daily_runs.read,
    load_unwanted,
    load_origins,
    load_images,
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
    """
    Put these files beside themselves, and return where they are.

    What says which songs stay is made anew so that no sync deletes one for want of it.
    """
    state_dir, stamp, moved = store.cfg.state_dir, new_stamp(()), {}
    anew: dict[Path, Callable[[], None]] = {
        manifest_path(state_dir): lambda: save_manifest(state_dir, _pins(store)),
        state_dir / daily_runs.FILENAME: lambda: daily_runs.write(state_dir, _all_spared(store)),
    }
    for file in files:
        aside = file.path.with_name(f"{file.path.name}.damaged-{stamp}")
        if make := anew.get(file.path):
            atomic_write_bytes(aside, read_bytes(file.path), lasting=True)
            make()
        else:
            replace(file.path, aside)
        moved[file.path] = aside
    return moved


def _all_spared(store: PlaylistStore) -> daily_runs.Runs:
    """Every song that only a day has, or no playlist: nobody knows which of them were to stay."""
    listed = {e.filename for name in store.names() if not is_daily(name) for e in store.load(name)}
    return daily_runs.Runs(spared=frozenset(path.name for path in orphans(store.cfg.tracks_dir, listed)))


def _pins(store: PlaylistStore) -> dict[str, list[dict[str, Any]]]:
    """Those of each playlist, also of one that a sync deleted, since they keep its songs."""
    snapshots = Snapshots(store.cfg.state_dir)
    pins = {name: _pins_of(store, snapshots, name) for name in {*store.names(), *snapshots.names()}}
    return {name: rows for name, rows in pins.items() if rows}


def _pins_of(store: PlaylistStore, snapshots: Snapshots, playlist: str) -> list[dict[str, Any]]:
    """The pins of the newest snapshot that can be read, and what came or was moved after it, by whomever."""
    taken = snapshots.list(playlist)
    entries = store.load(playlist) if store.exists(playlist) else _last_entries(store, taken)
    before, pins = _newest_readable(store, snapshots, taken)
    added = Counter(entry.filename for entry in entries) - Counter(entry.filename for entry in before)
    changed = added.keys() | _moved(before, entries)
    rows = {str(pin.get("file")): pin for pin in pins}
    for position, entry in enumerate(entries, start=1):
        if entry.filename in changed:
            rows.setdefault(entry.filename, pin_row(entry, position))
    return list(rows.values())


def _moved(before: list[PlaylistEntry], entries: list[PlaylistEntry]) -> set[str | None]:
    """The songs in both that have another place among these: the one that was moved, and those it passed."""
    old, new = [entry.filename for entry in before], [entry.filename for entry in entries]
    both = set(old).intersection(new)
    places = zip_longest((name for name in old if name in both), (name for name in new if name in both))
    return {name for place in places if len(set(place)) > 1 for name in place}


def _last_entries(store: PlaylistStore, taken: list[Path]) -> list[PlaylistEntry]:
    """What a playlist had that is gone."""
    texts = (read_if_there(path, "replace") or "" for path in reversed(taken))
    return next((entries for text in texts if (entries := store.codec.loads(text))), [])


def _newest_readable(
    store: PlaylistStore, snapshots: Snapshots, taken: list[Path]
) -> tuple[list[PlaylistEntry], list[dict[str, Any]]]:
    """The songs and pins of a playlist before its last change of which both are known."""
    for snapshot in reversed(taken):
        try:
            pins = snapshots.pins(snapshot)
            if pins is not None and all(isinstance(pin, dict) for pin in pins):
                return store.codec.read(snapshot), pins
        except (ValueError, TypeError):
            continue
    return [], []

"""Single-track edits: insert a track into, or remove tracks from, a playlist."""

from __future__ import annotations

from typing import Literal

from ..core.manifest import pin_track, unpin_track
from ..core.models import PlaylistEntry, TrackResult
from ..core.positions import resolve_insert_index
from ..core.store import PlaylistStore
from .duplicates import DuplicatePolicy

AddStatus = Literal["added", "moved", "skipped"]


def add_track(
    store: PlaylistStore,
    playlist: str,
    track: TrackResult,
    position: str | int = "end",
    on_duplicate: DuplicatePolicy = "skip",
    pin: bool = True,
    dry_run: bool = False,
) -> tuple[AddStatus, int]:
    """
    Insert `track` into `playlist` at `position` (created if missing).

    Args:
        on_duplicate: `skip` leaves an existing entry alone, `move` repositions it,
            anything else inserts another copy.
        pin: Record the track in `local_additions.json` so spotify-sync keeps it.

    Returns:
        `(status, 1-based position)`.
    """
    name = store.resolve(playlist)
    entries = store.load(name)
    existing_idx = next((i for i, e in enumerate(entries) if e.filename == track.path.name), None)

    if existing_idx is not None:
        if on_duplicate == "skip":
            return ("skipped", existing_idx + 1)
        if on_duplicate == "move":
            entries.pop(existing_idx)

    insert_at = resolve_insert_index(position, len(entries))
    entries.insert(insert_at, store.entry_for(track))

    store.link(track.path, name, dry_run=dry_run)
    store.write(name, entries, dry_run=dry_run)

    if pin and not dry_run:
        pin_track(store.cfg.state_dir, name, track.path.name, track.label, track.duration, position=position)

    status: AddStatus = "moved" if (existing_idx is not None and on_duplicate == "move") else "added"
    return (status, insert_at + 1)


def remove_tracks(store: PlaylistStore, playlist: str, target: str, dry_run: bool = False) -> list[str]:
    """
    Remove the track at 1-based index `target`, or every track whose filename/label contains it.

    Removed files are unlinked from the playlist folder and unpinned, unless another
    copy remains in the playlist.

    Returns:
        Filenames removed (empty if nothing matched).
    """
    name = store.resolve(playlist)
    entries = store.load(name)
    if not entries:
        return []

    removed: list[str] = []
    if target.isdigit():
        idx = int(target) - 1
        if 0 <= idx < len(entries):
            removed.append(entries.pop(idx).filename)
    else:
        needle = target.casefold()
        kept: list[PlaylistEntry] = []
        for e in entries:
            if needle in e.filename.casefold() or needle in e.label.casefold():
                removed.append(e.filename)
            else:
                kept.append(e)
        entries = kept

    if not removed or dry_run:
        return removed

    remaining = {e.filename for e in entries}
    for filename in removed:
        if filename not in remaining:
            store.unlink(filename, name)
            unpin_track(store.cfg.state_dir, name, filename)

    store.write(name, entries)
    return removed

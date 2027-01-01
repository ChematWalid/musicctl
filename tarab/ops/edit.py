"""Single-track edits: insert a track into, or remove tracks from, a playlist."""

from __future__ import annotations

from typing import Literal

from ..core.manifest import pin_track, unpin_track
from ..core.models import PlaylistEntry, TrackResult
from ..core.positions import resolve_insert_index
from ..core.store import PlaylistStore
from ..errors import TarabError
from .duplicates import DuplicatePolicy

AddStatus = Literal["added", "moved", "skipped"]


def add_track(
    store: PlaylistStore,
    playlist: str,
    track: TrackResult,
    position: str | int,
    on_duplicate: DuplicatePolicy = "skip",
    pin: bool = True,
    dry_run: bool = False,
    after: str = "",
) -> tuple[AddStatus, int]:
    """
    Insert `track` into `playlist` at `position` (created if missing).

    Raises:
        TarabError: If its file was deleted since it was found.

    Args:
        on_duplicate: `skip` leaves an existing entry alone, `move` repositions it,
            anything else inserts another copy.
        after: The file that was added just before, which this one goes behind. It counts only for a `position`
            from the start, where the later song would come first, and while the file is there.
        pin: Record the track in `local_additions.json` so spotify-sync keeps it.

    Returns:
        `(status, 1-based position)`.
    """
    if not (dry_run or track.path.is_file()):
        raise TarabError(f"“{track.label}” was not added: its file was deleted meanwhile.")
    name = store.resolve(playlist)
    entries = store.load(name)
    existing_idx = next((i for i, e in enumerate(entries) if e.filename == track.path.name), None)

    if existing_idx is not None:
        if on_duplicate == "skip":
            return ("skipped", existing_idx + 1)
        if on_duplicate == "move":
            entries.pop(existing_idx)

    insert_at = resolve_insert_index(position, len(entries))
    ahead_of = ""
    from_start = resolve_insert_index(position, len(entries) + 1) == insert_at
    before = next((i for i, e in enumerate(entries) if e.filename == after), None)
    if from_start and before is not None:
        position, ahead_of = (before + 2, "") if insert_at else ("start", after)
        insert_at = before + 1
    entries.insert(insert_at, store.entry_for(track))

    store.save(name, entries, dry_run=dry_run, prune=False)

    if pin and not dry_run:
        pin_track(store.cfg.state_dir, name, track.path.name, track.label, track.duration, position, ahead_of)

    status: AddStatus = "moved" if (existing_idx is not None and on_duplicate == "move") else "added"
    return (status, insert_at + 1)


def remove_tracks(store: PlaylistStore, playlist: str, target: str, dry_run: bool = False) -> list[str]:
    """
    Remove the track at 1-based index `target`, or every track whose filename/label contains it.

    A number above the length of the playlist is a text, such as a title of digits. 0 is nothing.

    Removed files are unlinked from the playlist folder and unpinned, unless another
    copy remains in the playlist.

    It is saved before unpinning: its snapshot keeps the pins for `undo`.

    Returns:
        Filenames removed (empty if nothing matched).
    """
    name = store.resolve(playlist)
    entries = store.load_required(name)
    removed: list[str] = []
    if target.isdecimal() and int(target) <= len(entries):
        if position := int(target):
            removed.append(entries.pop(position - 1).filename)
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
    store.save(name, entries)
    for filename in removed:
        if filename not in remaining:
            unpin_track(store.cfg.state_dir, name, filename)
    return removed

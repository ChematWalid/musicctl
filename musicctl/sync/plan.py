"""What a sync would change, for its dry run."""

from __future__ import annotations

from collections.abc import Collection

from ..core.models import PlaylistEntry
from ..core.store import PlaylistStore
from ..ui.planned import Planned, planned
from ..ui.plural import count


def playlist_changes(
    store: PlaylistStore, name: str, entries: list[PlaylistEntry], waiting: Collection[str]
) -> list[Planned]:
    """
    What becomes of the playlist `name` when it holds `entries`.

    One whose file is gone is downloaded again, so it is not removed.

    Args:
        waiting: Labels of songs that would be downloaded for it first.
    """
    if not store.exists(name):
        return [Planned(f"create the playlist {name} with {count(len(entries) + len(waiting), 'song')}")]
    before = store.load(name)
    had, has = [e.filename for e in before], [e.filename for e in entries]
    added = [e.label for e in entries if e.filename not in set(had)] + list(waiting)
    removed = [e.label for e in before if e.filename not in set(has) and e.label not in waiting]
    if not added and not removed and had != has:
        return [Planned(f"change the order of {name}")]
    return [
        *planned(f"add {count(len(added), 'song')} to {name}", added),
        *planned(f"remove {count(len(removed), 'song')} from {name}", removed, deletes=True),
    ]

"""Moving songs from one playlist into another."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from ..core.adding import position_for_new
from ..core.daily_names import is_daily
from ..core.store import PlaylistStore
from ..errors import UsageError
from ..smart.rules import filled_by_rules, same_name
from .entries import drop, indexes
from .playlists import check_targets
from .transform import insert_entries


@dataclass(frozen=True)
class Moved:
    """What was moved.

    Attributes:
        moved: The files, one per entry that left `playlist`.
        changed: The playlists that are different now. `into` is not one of them when it had all the songs.
    """

    playlist: str
    into: str
    moved: list[str]
    changed: list[str]


def _check_target(store: PlaylistStore, name: str, into: str) -> None:
    """Raises `UsageError` for a playlist that would lose the songs again, or that they are in already."""
    if into == name:
        raise UsageError(f"The songs are in '{name}' already. To move them inside it, use --to.")
    if same_name(into) in filled_by_rules(store.cfg):
        raise UsageError(
            f"'{into}' is a smart playlist: its rule chooses the songs, so none can be moved there."
        )
    if is_daily(into):
        raise UsageError(f"'{into}' gets other songs every week, so none can be moved there.")


def move_into(
    store: PlaylistStore,
    playlist: str,
    positions: Collection[int],
    into: str,
    at: str | None = None,
    dry_run: bool = False,
) -> Moved:
    """
    Move the entries at 1-based `positions`, in playlist order, to `at` in the playlist `into`: by default to
    where new songs go.

    A song that `into` has already only leaves `playlist`. `into` is written first: when it breaks off between the
    two, the songs are in both, and the same call again does the rest.

    Raises:
        UsageError: If a position does not exist, or `into` cannot take songs (then nothing is moved).
    """
    name, target = store.resolve(playlist), store.resolve(into)
    entries = store.load_required(name)
    chosen = [entries[i] for i in indexes(name, entries, positions)]
    check_targets(store, [into])
    _check_target(store, name, target)
    place = position_for_new(store.cfg, at)
    added = insert_entries(store, target, chosen, place, dup_mode="skip", dry_run=dry_run)["added"]
    files = drop(store, name, positions, dry_run)
    return Moved(name, target, files, [name, target] if added else [name])

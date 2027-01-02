"""Changes to the entries of a playlist by position: move, sort, drop."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import replace

from ..app import App
from ..core.daily_names import is_daily
from ..core.manifest import load_manifest, set_pins
from ..core.models import PlaylistEntry
from ..core.positions import resolve_insert_index
from ..core.store import PlaylistStore
from ..errors import UsageError
from ..smart.engine import candidates
from ..smart.rules import SmartRule, filled_by_rules, same_name
from ..smart.sorting import NEEDS_PLAYS, SORTERS, sort_tracks
from ..sync.state import SyncedPlaylists
from ..ui.plural import count

log = logging.getLogger("tarab")


def indexes(name: str, entries: list[PlaylistEntry], positions: Iterable[int]) -> list[int]:
    """0-based, sorted, unique indexes of 1-based `positions`; all must exist."""
    wanted = sorted(set(positions))
    if bad := [str(p) for p in wanted if not 1 <= p <= len(entries)]:
        raise UsageError(f"'{name}' has {count(len(entries), 'song')}: no position {', '.join(bad)}.")
    return [p - 1 for p in wanted]


def check_by_hand(store: PlaylistStore, name: str) -> None:
    """Raises `UsageError` if Tarab fills the playlist `name`: what is moved there would not stay."""
    if same_name(name) in filled_by_rules(store.cfg):
        raise UsageError(
            f"'{name}' is a smart playlist: its rule chooses the songs, so none can be moved there."
        )
    if is_daily(name):
        raise UsageError(f"'{name}' gets other songs every week, so none can be moved there.")


def _warn_unpinned(store: PlaylistStore, name: str, files: Iterable[str], what: str) -> None:
    """Warn when the next sync undoes an edit, because tracks of the service follow the service."""
    sources = SyncedPlaylists(store.cfg.state_dir).sources_of(name)
    pinned = {p.get("file") for p in load_manifest(store.cfg.state_dir).get(name, [])}
    if sources and not pinned.issuperset(files):
        log.warning("'%s' is synced from %s: the next sync %s.", name, ", ".join(sources), what)


def _settle_pins(
    store: PlaylistStore,
    name: str,
    entries: list[PlaylistEntry],
    moved: Mapping[str, tuple[int, str | int]],
) -> None:
    """
    Update the pins of `name` so that a sync gives the order of `entries`.

    Sync inserts pins one after another, so the moved ones go last, in their new order. A sync lists a pinned
    file once, also when the playlist has it several times.

    Args:
        moved: File -> its index in `entries` now, and the position to record for it.
    """
    pins = load_manifest(store.cfg.state_dir).get(name, [])
    index: dict[str, int] = {}
    for i, e in enumerate(entries):
        index.setdefault(e.filename, i)
    index |= {file: i for file, (i, _position) in moved.items()}
    absent = [p for p in pins if p.get("file") not in index]
    present = sorted(
        (p for p in pins if p.get("file") in index),
        key=lambda p: moved[p["file"]][0] if p["file"] in moved else -1,
    )
    present = [{**p, "position": moved[p["file"]][1]} if p["file"] in moved else p for p in present]
    files = {p["file"] for p in present}
    wanted = [e.filename for i, e in enumerate(entries) if e.filename not in files or index[e.filename] == i]
    result = [e for e in entries if e.filename not in files]
    store.insert_pins(result, present)
    if [e.filename for e in result] != wanted:
        numbered = [{**p, "position": wanted.index(p["file"]) + 1} for p in present]
        present = sorted(numbered, key=lambda p: int(p["position"]))
    set_pins(store.cfg.state_dir, name, [*absent, *present])


def move(
    store: PlaylistStore, playlist: str, positions: Iterable[int], to: str, dry_run: bool = False
) -> list[str]:
    """
    Move the entries at 1-based `positions`, in playlist order, so that the first ends up at `to`.

    Any other position is counted from the end.

    Returns:
        The files moved.

    Raises:
        UsageError: If a position does not exist, or Tarab fills the playlist (then nothing is moved).
        ValueError: If `to` is not a position.
    """
    name = store.resolve(playlist)
    check_by_hand(store, name)
    entries = store.load_required(name)
    chosen = indexes(name, entries, positions)
    block = [entries[i] for i in chosen]
    rest = [e for i, e in enumerate(entries) if i not in set(chosen)]
    at = resolve_insert_index(to, len(rest))
    fixed = resolve_insert_index(to, len(rest) + 1) == at
    files = [e.filename for e in block]
    result = [*rest[:at], *block, *rest[at:]]
    _warn_unpinned(store, name, files, "puts its own songs back in the order they have there")
    store.save(name, result, dry_run=dry_run)
    pinned = {p.get("file") for p in load_manifest(store.cfg.state_dir).get(name, [])}
    if not dry_run and pinned.intersection(files):
        moved: dict[str, tuple[int, str | int]] = {}
        for i, file in enumerate(files):
            moved.setdefault(file, (at + i, at + 1 + i if fixed and i else to))
        _settle_pins(store, name, result, moved)
    return files


def in_order(
    app: App, name: str, entries: list[PlaylistEntry], key: str, reverse: bool = False
) -> list[PlaylistEntry]:
    """`entries` of the playlist `name` in the order of a `SORTERS` key; files that are gone go last."""
    context = app.context()
    found = {c.filename: c for c in candidates(SmartRule("", source=(name,)), context)}
    if key in NEEDS_PLAYS:
        context.fill_plays(list(found.values()))
    context.save()
    copies = [(replace(found[e.filename]), e) for e in entries if e.filename in found]
    entry_of = {id(c): e for c, e in copies}
    order = [c for c, _e in copies]
    sort_tracks(order, key, reverse)
    return [entry_of[id(c)] for c in order] + [e for e in entries if e.filename not in found]


def sort(app: App, playlist: str, key: str, reverse: bool = False, dry_run: bool = False) -> list[str]:
    """
    Put the entries of `playlist` in the order of a `SORTERS` key for good; files that are gone go last.

    Returns:
        The files in their new order.

    Raises:
        UsageError: If there is no such key.
    """
    if key not in SORTERS:
        raise UsageError(f"Playlists cannot be sorted by {key!r} (known: {', '.join(sorted(SORTERS))}).")
    store = app.store
    name = store.resolve(playlist)
    result = in_order(app, name, store.load_required(name), key, reverse)
    files = [e.filename for e in result]
    _warn_unpinned(store, name, files, "puts its own songs back in the order they have there")
    store.save(name, result, dry_run=dry_run)
    pinned = {p.get("file") for p in load_manifest(store.cfg.state_dir).get(name, [])}
    if not dry_run and pinned:
        moved: dict[str, tuple[int, str | int]] = {}
        for i, file in enumerate(files):
            if file in pinned:
                moved.setdefault(file, (i, i + 1))
        _settle_pins(store, name, result, moved)
    return files


def drop(store: PlaylistStore, playlist: str, positions: Iterable[int], dry_run: bool = False) -> list[str]:
    """
    Remove exactly the entries at 1-based `positions`; a file is unpinned when no entry of it remains.

    It is saved before unpinning: its snapshot keeps the pins for `undo`.

    Returns:
        The files removed, one per entry.

    Raises:
        UsageError: If a position does not exist (then nothing is removed).
    """
    name, state_dir = store.resolve(playlist), store.cfg.state_dir
    entries = store.load_required(name)
    chosen = indexes(name, entries, positions)
    files = [entries[i].filename for i in chosen]
    result = [e for i, e in enumerate(entries) if i not in set(chosen)]
    _warn_unpinned(store, name, files, "brings back songs that are still in the playlist there")
    store.save(name, result, dry_run=dry_run)
    if not dry_run:
        gone = set(files) - {e.filename for e in result}
        pins = load_manifest(state_dir).get(name, [])
        kept = [p for p in pins if p.get("file") not in gone]
        if len(kept) < len(pins):
            set_pins(state_dir, name, kept)
            _settle_pins(store, name, result, {})
    return files

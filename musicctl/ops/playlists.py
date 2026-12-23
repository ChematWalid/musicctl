"""Whole playlists (create, rename, delete, sort) and edits by position (move, drop)."""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace
from typing import Any

from ..app import App
from ..core.config import MusicConfig
from ..core.manifest import load_manifest, set_pins
from ..core.models import PlaylistEntry
from ..core.naming import sanitize_filename
from ..core.positions import resolve_insert_index
from ..core.store import PlaylistStore
from ..errors import UsageError
from ..remotes import forget_bases, linked_remotes, move_bases
from ..services.place import Source
from ..services.queue import rename_source
from ..services.ytmusic import PushState
from ..smart.engine import candidates
from ..smart.rules import SmartRule
from ..smart.sorting import NEEDS_PLAYS, SORTERS, sort_tracks
from ..sync.state import SyncedPlaylists
from ..ui.plural import count

log = logging.getLogger("musicctl")

MAX_NAME_BYTES = 200  # file systems allow 255, including the extension and the suffix of temporary files


def usable_name(raw: str) -> str:
    """`raw` as a playlist is stored, without unsafe characters. Raises `UsageError` when nothing is left."""
    name = sanitize_filename(raw, "")
    if not name:
        raise UsageError(f"Not a usable playlist name: {raw!r}")
    if len(name.encode()) > MAX_NAME_BYTES:
        raise UsageError(f"The playlist name is too long (at most {MAX_NAME_BYTES} bytes).")
    return name


def _free_name(store: PlaylistStore, raw: str, renaming: str = "") -> str:
    """`raw` as a playlist name that nothing uses yet, except the playlist `renaming` itself."""
    name = usable_name(raw)
    if name == renaming:
        raise UsageError(f"The playlist is already called '{name}'.")
    for other in store.names():
        if other != renaming and other.casefold() == name.casefold():
            raise UsageError(f"Playlist '{other}' exists already.")
    folder, current = store.folder(name), store.folder(renaming)
    if folder.exists() and not (renaming and current.exists() and folder.samefile(current)):
        if not folder.is_dir() or any(folder.iterdir()):
            raise UsageError(f"{folder} exists already and is not empty; move it away first.")
    return name


def _names(value: Any) -> list[str]:
    return [str(v).casefold() for v in (value if isinstance(value, list) else [value or ""])]


def _is_smart(cfg: MusicConfig, name: str) -> bool:
    return name.casefold() in (sanitize_filename(rule).casefold() for rule in cfg.section("smart"))


def _config_uses(cfg: MusicConfig, name: str) -> list[str]:
    """Config keys that name the playlist `name`."""
    wanted = name.casefold()
    uses = [
        f"[sinks.{sink}] playlists"
        for sink, table in cfg.section("sinks").items()
        if isinstance(table, dict) and wanted in _names(table.get("playlists"))
    ]
    for rule, table in cfg.section("smart").items():
        if not isinstance(table, dict):
            continue
        where = str(table.get("where", "")).casefold()
        uses += [
            f'[smart."{rule}"] {key}'
            for key in ("source", "in_playlist", "not_in_playlist")
            if wanted in _names(table.get(key))
        ]
        if "playlist" in where and wanted in where:
            uses.append(f'[smart."{rule}"] where')
    return uses


def _warn_config_uses(cfg: MusicConfig, name: str) -> None:
    if uses := _config_uses(cfg, name):
        log.warning("config.toml still names '%s' in %s; edit it there.", name, ", ".join(uses))


def _warn_overwritten(cfg: MusicConfig, name: str) -> None:
    """Warn when something else writes the playlist that is about to be called `name`."""
    if _is_smart(cfg, name):
        log.warning("'%s' is a smart playlist in config.toml: its next rebuild replaces the tracks.", name)
    if sources := SyncedPlaylists(cfg.state_dir).sources_of(name):
        log.warning("'%s' is synced from %s: the next sync replaces the tracks.", name, ", ".join(sources))


def _rename_push_state(cfg: MusicConfig, old: str, new: str) -> None:
    """Move the YouTube Music playlist id recorded for `old` (if any) to `new`."""
    state = PushState(cfg.state_dir)
    before = dict(state.playlists)
    state.playlists.pop(new, None)
    if old in before:
        state.playlists[new] = state.playlists.pop(old)
    if state.playlists != before:
        state.save()


def _warn_services(cfg: MusicConfig, name: str, text: str) -> None:
    """Warn with `text` when `name` was pushed to or pulled from a music service."""
    pushed = {"ytmusic"} if name in PushState(cfg.state_dir).playlists else set()
    if services := sorted({*linked_remotes(cfg.state_dir, name), *pushed}):
        log.warning("'%s' %s on %s.", name, text, ", ".join(services))


def create(store: PlaylistStore, raw_name: str, dry_run: bool = False) -> str:
    """
    Create an empty playlist; returns its name.

    Raises:
        UsageError: If the name is taken (in any case) or unusable.
    """
    cfg = store.cfg
    name = _free_name(store, raw_name)
    _warn_overwritten(cfg, name)
    store.save(name, [], dry_run=dry_run, prune=False)
    if not dry_run:  # nothing recorded for an earlier playlist of that name applies to this one
        set_pins(cfg.state_dir, name, [])
        SyncedPlaylists(cfg.state_dir).forget(name)
        forget_bases(cfg.state_dir, name)
        _rename_push_state(cfg, "", name)
    return name


def rename(
    app: App, raw_old: str, raw_new: str, dry_run: bool = False, leave: Collection[str] = ()
) -> tuple[str, str]:
    """
    Rename a playlist with its links, pins, undo history, local player copies and links to services.

    A playlist written by `sync` becomes the user's own: the source knows only the old name, and
    would otherwise remove the renamed playlist as deleted.

    Args:
        leave: Snapshots to leave under the old name (see `Snapshots.rename`).

    Returns:
        `(old name, new name)` as stored.

    Raises:
        UsageError: If the new name is taken (in any case) or unusable. Nothing is ever overwritten.
    """
    store, cfg, state_dir = app.store, app.cfg, app.cfg.state_dir
    old = store.resolve(raw_old)
    entries = store.load_required(old)
    new = _free_name(store, raw_new, renaming=old)
    synced, pins = SyncedPlaylists(state_dir), load_manifest(state_dir).get(old, [])
    if sources := synced.sources_of(old):
        log.warning(
            "'%s' is synced from %s: the next sync creates it again and no longer updates '%s', "
            "unless you rename it there too.",
            old,
            ", ".join(sources),
            new,
        )
    if _is_smart(cfg, old):
        log.warning(
            "'%s' is a smart playlist: it comes back at the next rebuild; rename it in config.toml.", old
        )
    _warn_config_uses(cfg, old)
    _warn_services(cfg, old, "keeps its title")
    _warn_overwritten(cfg, new)
    if dry_run:
        return old, new
    store.rename(old, new, leave)
    set_pins(state_dir, old, [])
    set_pins(state_dir, new, pins)
    synced.forget(old)
    synced.forget(new)
    move_bases(state_dir, old, new)
    _rename_push_state(cfg, old, new)
    rename_source(cfg, Source("playlist", old), Source("playlist", new))
    app.remove_from_players(old)
    store.export(new, entries)
    return old, new


def delete(app: App, raw_names: Iterable[str], dry_run: bool = False) -> list[str]:
    """
    Delete playlists here and in local players (never on a service); `undo NAME` restores each.

    Raises:
        PlaylistNotFoundError: If one does not exist (then none is deleted).
    """
    store, cfg = app.store, app.cfg
    names = list(dict.fromkeys(store.resolve(n) for n in raw_names))
    for name in names:
        store.load_required(name)
    synced = SyncedPlaylists(cfg.state_dir)
    for name in names:
        if sources := synced.sources_of(name):
            log.warning(
                "'%s' is synced from %s: it comes back at the next sync unless you delete it there too.",
                name,
                ", ".join(sources),
            )
        if _is_smart(cfg, name):
            log.warning(
                "'%s' is a smart playlist: it comes back at the next rebuild; remove it from config.toml.",
                name,
            )
        _warn_config_uses(cfg, name)
        _warn_services(cfg, name, "was deleted here only; delete it yourself")
        store.delete(name, dry_run=dry_run)
        app.remove_from_players(name, dry_run)
        if not dry_run:
            set_pins(cfg.state_dir, name, [])
            synced.forget(name)  # else a sync could remove a new playlist of that name
    return names


def _indexes(name: str, entries: list[PlaylistEntry], positions: Iterable[int]) -> list[int]:
    """0-based, sorted, unique indexes of 1-based `positions`; all must exist."""
    wanted = sorted(set(positions))
    if bad := [str(p) for p in wanted if not 1 <= p <= len(entries)]:
        raise UsageError(f"'{name}' has {count(len(entries), 'song')}: no position {', '.join(bad)}.")
    return [p - 1 for p in wanted]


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

    Args:
        moved: File -> its index in `entries` now, and the position to record for it.
    """
    pins = load_manifest(store.cfg.state_dir).get(name, [])
    index: dict[str, int] = {}
    for i, e in enumerate(entries):
        index.setdefault(e.filename, i)
    index |= {file: i for file, (i, _position) in moved.items()}
    absent = [p for p in pins if p.get("file") not in index]
    # Sync inserts pins one after another, so the moved ones go last, in their new order.
    present = sorted(
        (p for p in pins if p.get("file") in index),
        key=lambda p: moved[p["file"]][0] if p["file"] in moved else -1,
    )
    present = [{**p, "position": moved[p["file"]][1]} if p["file"] in moved else p for p in present]
    files = {p["file"] for p in present}
    # A sync lists a pinned file once, also when the playlist has it several times.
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

    Returns:
        The files moved.

    Raises:
        UsageError: If a position does not exist (then nothing is moved).
        ValueError: If `to` is not a position.
    """
    name = store.resolve(playlist)
    entries = store.load_required(name)
    chosen = _indexes(name, entries, positions)
    block = [entries[i] for i in chosen]
    rest = [e for i, e in enumerate(entries) if i not in set(chosen)]
    at = resolve_insert_index(to, len(rest))
    fixed = resolve_insert_index(to, len(rest) + 1) == at  # else counted from the end
    files = [e.filename for e in block]
    result = [*rest[:at], *block, *rest[at:]]
    _warn_unpinned(store, name, files, "puts its own tracks back in the order they have there")
    store.save(name, result, dry_run=dry_run)
    pinned = {p.get("file") for p in load_manifest(store.cfg.state_dir).get(name, [])}
    if not dry_run and pinned.intersection(files):
        moved: dict[str, tuple[int, str | int]] = {}
        for i, file in enumerate(files):
            moved.setdefault(file, (at + i, at + 1 + i if fixed and i else to))
        _settle_pins(store, name, result, moved)
    return files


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
    store, context = app.store, app.context()
    name = store.resolve(playlist)
    entries = store.load_required(name)
    found = {c.filename: c for c in candidates(SmartRule("", source=(name,)), context, with_tags=True)}
    if key in NEEDS_PLAYS:
        context.fill_plays(list(found.values()))
    context.save()
    copies = [(replace(found[e.filename]), e) for e in entries if e.filename in found]
    entry_of = {id(c): e for c, e in copies}
    order = [c for c, _e in copies]
    sort_tracks(order, key, reverse)
    result = [entry_of[id(c)] for c in order] + [e for e in entries if e.filename not in found]
    files = [e.filename for e in result]
    _warn_unpinned(store, name, files, "puts its own tracks back in the order they have there")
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

    Returns:
        The files removed, one per entry.

    Raises:
        UsageError: If a position does not exist (then nothing is removed).
    """
    name, state_dir = store.resolve(playlist), store.cfg.state_dir
    entries = store.load_required(name)
    chosen = _indexes(name, entries, positions)
    files = [entries[i].filename for i in chosen]
    result = [e for i, e in enumerate(entries) if i not in set(chosen)]
    _warn_unpinned(store, name, files, "brings back tracks that are still in the playlist there")
    store.save(name, result, dry_run=dry_run)  # before unpinning: its snapshot keeps the pins for `undo`
    if not dry_run:
        gone = set(files) - {e.filename for e in result}
        pins = load_manifest(state_dir).get(name, [])
        kept = [p for p in pins if p.get("file") not in gone]
        if len(kept) < len(pins):
            set_pins(state_dir, name, kept)
            _settle_pins(store, name, result, {})
    return files

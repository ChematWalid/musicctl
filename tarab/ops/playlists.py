"""Whole playlists: create, rename, delete, keep at the top."""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable
from typing import Any

from ..app import App
from ..core.config import MusicConfig
from ..core.favourites import set_favourites
from ..core.liked import liked_name
from ..core.manifest import load_manifest, set_pins
from ..core.naming import sanitize_filename
from ..core.playlist_covers import PlaylistCovers
from ..core.store import PlaylistStore
from ..errors import UsageError
from ..remotes import forget_bases, linked_remotes, move_bases
from ..services.place import Source
from ..services.queue import rename_source
from ..services.ytmusic import PushState
from ..smart.rules import filled_by_rules
from ..sync.state import SyncedPlaylists
from .likes import remember as remember_liked

log = logging.getLogger("tarab")

MAX_NAME_BYTES = 200
"""File systems allow 255, with the extension and the suffix of temporary files."""


def usable_name(raw: str) -> str:
    """`raw` as a playlist is stored, without unsafe characters. Raises `UsageError` when nothing is left."""
    name = sanitize_filename(raw, "")
    if not name:
        raise UsageError(f"Not a usable playlist name: {raw!r}")
    if len(name.encode()) > MAX_NAME_BYTES:
        raise UsageError(f"The playlist name is too long (at most {MAX_NAME_BYTES} bytes).")
    return name


def check_targets(store: PlaylistStore, names: Iterable[str]) -> None:
    """Raises `UsageError` if one of the playlists is not there and cannot be made."""
    there = store.names()
    for name in names:
        if store.resolve(name) not in there:
            usable_name(name)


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
    if name.casefold() in filled_by_rules(cfg):
        log.warning("'%s' is a smart playlist in config.toml: its next rebuild replaces the songs.", name)
    if sources := SyncedPlaylists(cfg.state_dir).sources_of(name):
        log.warning("'%s' is synced from %s: the next sync replaces the songs.", name, ", ".join(sources))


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

    Nothing that was recorded for an earlier playlist of that name applies to this one.

    Raises:
        UsageError: If the name is taken (in any case) or unusable.
    """
    cfg = store.cfg
    name = _free_name(store, raw_name)
    _warn_overwritten(cfg, name)
    store.save(name, [], dry_run=dry_run, prune=False)
    if not dry_run:
        set_favourites(cfg.state_dir, [name], False)
        PlaylistCovers(cfg.state_dir).clear([name])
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
    was_liked = old == liked_name(store)
    synced, pins = SyncedPlaylists(state_dir), load_manifest(state_dir).get(old, [])
    if sources := synced.sources_of(old):
        log.warning(
            "'%s' is synced from %s: the next sync creates it again and no longer updates '%s', "
            "unless you rename it there too.",
            old,
            ", ".join(sources),
            new,
        )
    if old.casefold() in filled_by_rules(cfg):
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
    if was_liked:
        remember_liked(cfg, new)
    app.remove_from_players(old)
    store.export(new, entries)
    return old, new


def existing(store: PlaylistStore, raw_names: Iterable[str]) -> list[str]:
    """The names as stored, each once. Raises `PlaylistNotFoundError` if one does not exist."""
    names = list(dict.fromkeys(store.resolve(n) for n in raw_names))
    for name in names:
        store.load_required(name)
    return names


def keep_at_top(
    store: PlaylistStore, raw_names: Iterable[str], favourite: bool, dry_run: bool = False
) -> list[str]:
    """
    Keep playlists at the top of the window's list, or no longer; returns their names.

    Raises:
        PlaylistNotFoundError: If one does not exist (then nothing changes).
    """
    names = existing(store, raw_names)
    if not dry_run:
        set_favourites(store.cfg.state_dir, names, favourite)
    return names


def delete(app: App, raw_names: Iterable[str], dry_run: bool = False) -> list[str]:
    """
    Delete playlists here and in local players (never on a service); `undo NAME` restores each.

    A sync forgets them, else it could remove a new playlist of that name.

    Raises:
        PlaylistNotFoundError: If one does not exist (then none is deleted).
    """
    store, cfg = app.store, app.cfg
    names = existing(store, raw_names)
    synced = SyncedPlaylists(cfg.state_dir)
    for name in names:
        if sources := synced.sources_of(name):
            log.warning(
                "'%s' is synced from %s: it comes back at the next sync unless you delete it there too.",
                name,
                ", ".join(sources),
            )
        if name.casefold() in filled_by_rules(cfg):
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
            synced.forget(name)
    return names


class Wanted:
    """
    The playlists that songs are being downloaded for, which others can rename or delete meanwhile.

    The songs then go into a new playlist of the same name, and the user is told.
    """

    def __init__(self, store: PlaylistStore, names: Iterable[str]) -> None:
        self._store = store
        self._there = {name for name in map(store.resolve, names) if store.exists(name)}

    def look(self) -> None:
        """Tell which are gone, each once. The library is locked, and the songs come next."""
        for name in sorted(self._there):
            if not self._store.exists(name):
                self._there.remove(name)
                log.warning(
                    "The playlist '%s' was renamed or deleted meanwhile. The new songs are in a new one of that name.",
                    name,
                )

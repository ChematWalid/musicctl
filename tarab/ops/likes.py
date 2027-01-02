"""Liked songs: a normal playlist, which `like` and `unlike` change."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from ..app import App
from ..core.adding import position_for_new
from ..core.config import MusicConfig
from ..core.liked import KNOWN, SETTING, chosen_name, liked_files, liked_name
from ..core.manifest import load_manifest
from ..core.models import TrackResult
from ..core.store import PlaylistStore
from ..core.toml import set_key
from ..errors import UsageError
from ..smart.tags import TagCache
from ..sync.state import SyncedPlaylists
from .config_file import rewrite
from .tracks import remove_files
from .transform import insert_entries

log = logging.getLogger("tarab")

Wish = Literal["like", "unlike", "toggle"]


@dataclass(frozen=True)
class Changed:
    """Which files are liked now, and which no longer are; those that were so before are in neither."""

    playlist: str
    liked: list[str] = field(default_factory=list)
    unliked: list[str] = field(default_factory=list)


def remember(cfg: MusicConfig, name: str) -> None:
    """Notes in the config that `name` is the playlist of liked songs."""
    if cfg.path is None or not cfg.path.is_file():
        log.warning(
            "%r cannot be noted as the playlist of liked songs: there is no config file.",
            name,
            extra={"action": "create_config"},
        )
        return
    rewrite(cfg, cfg.path, lambda text: set_key(text, SETTING, name))


def _like(store: PlaylistStore, name: str, files: Sequence[str]) -> None:
    tags = TagCache(store.cfg.state_dir)
    paths = [store.cfg.tracks_dir / file for file in files]
    songs = [TrackResult(path, path.stem, tags.get(path).duration, reused=True) for path in paths]
    tags.save()
    entries = [store.entry_for(song) for song in songs]
    insert_entries(store, name, entries, position_for_new(store.cfg), dup_mode="skip")


def _warn_synced(store: PlaylistStore, name: str, files: Sequence[str]) -> None:
    """Warn when the next sync brings back one of `files`, because the service has it."""
    sources = SyncedPlaylists(store.cfg.state_dir).sources_of(name)
    pinned = {pin.get("file") for pin in load_manifest(store.cfg.state_dir).get(name, [])}
    if sources and not pinned.issuperset(files):
        log.warning("'%s' is synced from %s: unlike it there too.", name, ", ".join(sources))


def change(app: App, files: Sequence[str], wish: Wish, dry_run: bool = False) -> Changed:
    """
    Like or unlike `files` of the library.

    The playlist is remembered, so that a new one called "Liked" does not take its place.

    Raises:
        UsageError: If one is not in the library. Then nothing is changed. To unlike a song, it only has to
            be liked: its file may be gone.
    """
    store = app.store
    files = list(dict.fromkeys(files))
    name, before = liked_name(store), liked_files(store)
    liked = [file for file in files if file not in before] if wish != "unlike" else []
    unliked = [file for file in files if file in before] if wish != "like" else []
    for file in files:
        if file not in unliked and (Path(file).name != file or not (store.cfg.tracks_dir / file).is_file()):
            raise UsageError(f"The library has no file {file!r}.")
    if not dry_run:
        if unliked:
            _warn_synced(store, name, unliked)
            remove_files(store, name, unliked)
        if liked:
            _like(store, name, liked)
        if liked and name != KNOWN[0] and not chosen_name(store):
            remember(app.cfg, name)
    return Changed(name, liked, unliked)

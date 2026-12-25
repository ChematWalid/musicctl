"""Sink interface: a player, app or service that mirrors the canonical playlists."""

from __future__ import annotations

import logging
from typing import Any, Protocol, runtime_checkable

from ..core.config import MusicConfig
from ..core.models import PlaylistEntry
from ..errors import SettingError
from ..registry import Registry

log = logging.getLogger("musicctl")


@runtime_checkable
class Sink(Protocol):
    """Mirrors canonical playlists into one player/app/service.

    `export` runs on every playlist write and should only touch files the sink owns.
    `refresh` runs once at the end of a command (unless `--no-refresh`) to make the
    player reload; it may call external programs.

    Attributes:
        name: Registry name, also the config table `[sinks.<name>]`.
        description: One line for `musicctl players list`.
    """

    name: str
    description: str

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Whether the sink is active when `[sinks.<name>] enabled` is not set."""
        ...

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """Write this sink's copy of `playlist` (no-op for sinks that only refresh)."""
        ...

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Make the player pick up changes to `playlists`. Returns True on success."""
        ...

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete this sink's copy of a playlist that no longer exists."""
        ...


SINKS: Registry[Sink] = Registry("sink", "musicctl.sinks")


def is_enabled(sink: Sink, cfg: MusicConfig) -> bool:
    """Resolve `[sinks.<name>] enabled`, falling back to the sink's own default."""
    options = cfg.section("sinks", sink.name)
    if "enabled" in options:
        return bool(options["enabled"])
    return sink.default_enabled(cfg)


def enabled_sinks(cfg: MusicConfig) -> list[Sink]:
    """All registered sinks that are enabled for `cfg`, in registration order."""
    return [sink for _name, sink in SINKS.items() if is_enabled(sink, cfg)]


def without_folder(sink_name: str) -> bool:
    """Tell that `dir` is missing. Always False: nothing was refreshed."""
    log.warning("%s", SettingError(f"sinks.{sink_name}.dir", "is needed."), extra={"action": "edit_settings"})
    return False


def options(cfg: MusicConfig, sink_name: str) -> dict[str, Any]:
    """The `[sinks.<sink_name>]` table (empty if absent)."""
    return cfg.section("sinks", sink_name)

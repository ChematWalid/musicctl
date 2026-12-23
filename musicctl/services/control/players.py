"""Which player is meant, and what it does."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import replace

from ...core.config import MusicConfig
from ...errors import MusicctlError
from ...platform.media import bus_players
from .. import last_played, player_settings
from ..listening import watched_players
from ..place import SHUFFLES
from ..player import (
    PLAYERS,
    Started,
    last_controlled,
    started_players,
)
from .mpris import MprisControl
from .mpv import MpvControl
from .state import Control, Status, status_of

log = logging.getLogger("musicctl")


def _controls(cfg: MusicConfig, name: str, bus: bool) -> Iterator[Control]:
    """Players called `name` (default: `[watch] players`), those musicctl started first."""
    started = [p for p in started_players(cfg) if name in ("", p.player)]
    mpvs = [MpvControl(cfg, p) for p in started if p.player == "mpv"]
    yield from mpvs
    if not bus or (mpvs and len(mpvs) == len(started)):
        return  # no need to ask the bus
    try:
        yield from sorted(on_bus(cfg, name, started), key=lambda c: c.started is None)
    except MusicctlError as exc:
        log.warning("Only mpv started by musicctl can be controlled. %s", exc)


def on_bus(cfg: MusicConfig, name: str, started: list[Started]) -> list[MprisControl]:
    """Players called `name` (default: all known ones) on the session bus. Raises `MusicctlError` without it."""
    found = {p.pid: p for p in bus_players([name] if name else watched_players(cfg) + list(PLAYERS))}
    controls = [
        MprisControl(cfg, p, next((s for s in started if s.owns(pid)), None)) for pid, p in found.items()
    ]
    # mpv-mpris: an mpv that musicctl started has its socket
    return [c for c in controls if c.started is None or c.started.player != "mpv"]


def control_of(cfg: MusicConfig, started: Started) -> Control | None:
    """How to reach `started` (None: not on the bus yet). Raises `MusicctlError` without a bus."""
    if started.player == "mpv":
        return MpvControl(cfg, started)
    bus = next((p for p in bus_players([started.player]) if started.owns(p.pid)), None)
    return MprisControl(cfg, bus, started) if bus else None


def find(cfg: MusicConfig, name: str = "", bus: bool = True) -> tuple[Control, Status] | None:
    """The player to show or control: one musicctl started, else one that plays, else the last one paused."""
    found = []
    for control in _controls(cfg, name, bus):
        try:
            found.append((control, control.status()))
        except MusicctlError as exc:
            log.info("%s", exc)  # it has just quit
    order = ("playing", "paused", "stopped")
    last = last_controlled(cfg)
    return min(
        found,
        key=lambda f: (f[0].started is None, order.index(f[1].state), f[0].name != last),
        default=None,
    )


def status(cfg: MusicConfig, name: str = "") -> Status:
    """What player `name` does (default: the one musicctl started, else the one that plays)."""
    found = find(cfg, name)
    if found:
        return found[1]
    return Status() if name else idle(cfg)


def idle(cfg: MusicConfig) -> Status:
    """No player runs: what the next one takes over."""
    saved = player_settings.load(cfg.state_dir)
    return Status(
        volume=saved.volume,
        muted=saved.muted,
        shuffle=saved.shuffle,
        shuffle_modes=SHUFFLES,
        repeat=saved.repeat or "off",
    )


def last(cfg: MusicConfig) -> Status | None:
    """What `play --resume` would play, as a `Status` without a player (None: nothing)."""
    place = last_played.resumable(cfg.state_dir)
    if place is None:
        return None
    song, modes = place.current, idle(cfg)
    artist, separator, title = song.label.partition(" - ")
    now = status_of(
        cfg,
        None,
        "stopped",
        (artist, title, "") if separator else ("", song.label, ""),
        song.path,
        (place.seconds, song.duration if song.duration > 0 else None),
        modes.volume,
        False,
    )
    repeats = modes.repeat == "all"
    return replace(
        now,
        has_next=repeats or place.position < len(place.songs),
        has_previous=repeats or place.position > 1,
        muted=modes.muted,
        shuffle=modes.shuffle,
        shuffle_modes=modes.shuffle_modes,
        repeat=modes.repeat,
        source=place.source,
    )

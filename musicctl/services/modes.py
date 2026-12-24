"""Shuffle, repeat and mute: switched while music plays, and kept for the next list."""

from __future__ import annotations

import time
from collections.abc import Sequence

from ..core.config import MusicConfig
from ..errors import MusicctlError
from . import player_settings
from .control import POLL_SECONDS, REACT_SECONDS, Control, MpvControl, Status, find, idle
from .place import SHUFFLES, Draw
from .player import way_to_mpv
from .player_settings import REPEATS
from .queue import shuffle_queue

MUTES = ("off", "on")


def _following(modes: Sequence[str], now: str | None) -> str:
    """The mode after `now`."""
    return modes[(modes.index(now) + 1) % len(modes)] if now in modes else modes[0]


def set_mode(cfg: MusicConfig, mode: str, value: str, draw: Draw, name: str = "") -> Status:
    """
    Set `shuffle`, `repeat` or `mute`, and return the status after it.

    Without a player, shuffle and repeat are kept for the next list.

    Args:
        value: "": the one after the present one.
        name: The player; default as in `status`.

    Raises:
        MusicctlError: If the player cannot do it.
    """
    found = find(cfg, name)
    if found is None:
        if name or mode == "mute":
            raise MusicctlError(f"{name} is not running." if name else "No player is running.")
        return _set_for_later(cfg, mode, value)
    return set_mode_of(cfg, *found, mode, value, draw)


def set_mode_of(
    cfg: MusicConfig, control: Control, before: Status, mode: str, value: str, draw: Draw
) -> Status:
    """
    `set_mode` for the player `control`, whose status is `before`.

    Those of a player that the user opened are not remembered.
    """
    field = "muted" if mode == "mute" else mode
    present = getattr(before, field)
    if present is None:
        if mode == "mute":
            raise MusicctlError(f"Mute needs mpv, not {control.name}.", action=way_to_mpv())
        raise MusicctlError(f"{control.name} cannot {mode}.")
    if mode == "mute":
        value = value if value in MUTES else _following(MUTES, "on" if present else "off")
    elif mode == "repeat":
        value = value or _following(REPEATS, present)
    else:
        value = value or _following(before.shuffle_modes, present)
    if mode == "shuffle" and isinstance(control, MpvControl):
        shuffle_queue(control, next(m for m in SHUFFLES if m == value), draw)
    else:
        control.set_mode(field, value)
    now = _await(control, field, value == "on" if mode == "mute" else value)
    if control.started is not None:
        player_settings.update(cfg.state_dir, **{field: getattr(now, field)})
    return now


def _set_for_later(cfg: MusicConfig, mode: str, value: str) -> Status:
    saved = player_settings.load(cfg.state_dir)
    present, modes = (saved.shuffle, SHUFFLES) if mode == "shuffle" else (saved.repeat or "off", REPEATS)
    player_settings.update(cfg.state_dir, **{mode: value or _following(modes, present)})
    return idle(cfg)


def _await(control: Control, field: str, value: object) -> Status:
    """The status once `field` is `value`. Raises `MusicctlError` when it stays another one."""
    deadline = time.monotonic() + REACT_SECONDS
    while getattr(now := control.status(), field) != value:
        if time.monotonic() > deadline:
            raise MusicctlError(f"{control.name} did not react.")
        time.sleep(POLL_SECONDS)
    return now

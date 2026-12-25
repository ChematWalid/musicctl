"""Carrying out what the user asks of a player."""

from __future__ import annotations

import logging
import time
from collections.abc import Collection

from ...core.config import MusicConfig
from ...errors import MusicctlError
from .. import last_played, player_settings
from ..player import (
    remember_controlled,
    started_players,
)
from .mpv import MpvControl
from .players import find, idle, on_bus, status
from .state import Control, LastTrackError, Status

log = logging.getLogger("musicctl")


RESTART_SECONDS = 3.0
"""Later in a song, `previous` goes to its beginning."""
REACT_SECONDS = 2.0
POLL_SECONDS = 0.05


def _reacted(action: str, before: Status, now: Status, target: float) -> bool:
    """
    Whether the player has carried out `action`.

    cliamp rounds the volume to its own scale. A jump has worked when it is nearer to the target than to the
    old position, unless the two are the same place. While it is still loading it cannot seek, and may even
    name the old track.
    """
    match action:
        case "pause":
            return now.state != "playing"
        case "resume":
            return now.state == "playing"
        case "toggle":
            return now.state != before.state
        case "stop":
            return now.state == "stopped"
        case "volume":
            return now.volume != before.volume or abs((now.volume or 0) - target) <= 1
        case "seek":
            if now.position is None or before.position is None:
                return False
            off = abs(now.position - target)
            moved = off <= abs(now.position - before.position) or abs(target - before.position) < 0.5
            return off <= REACT_SECONDS + 1 and moved
        case _:
            if now.position is None and before.position is not None:
                return False
            moved = now.track != before.track or (now.position or 0) < (before.position or 0)
            return now.state != "stopped" and moved


def act(cfg: MusicConfig, action: str, value: float = 0.0, relative: bool = False, name: str = "") -> Status:
    """
    Carry out one of `ACTIONS` and return the status after it.

    Args:
        value: Seconds for `seek` (kept inside the track), 0 to 100 for `volume`.
        relative: `value` seeks from the current position.
        name: The player; default as in `status`.

    Raises:
        LastTrackError: For `next` on the last track.
        MusicctlError: If no player runs, or it cannot do this, or does not.
    """
    found = find(cfg, name)
    if found is None:
        raise MusicctlError(f"{name} is not running." if name else "No player is running.")
    return act_on(cfg, *found, action, value, relative)


def act_on(
    cfg: MusicConfig,
    control: Control,
    before: Status,
    action: str,
    value: float = 0.0,
    relative: bool = False,
) -> Status:
    """
    `act` for the player `control`, whose status is `before`.

    A preview leaves the list that waited for it. At the very end, players go on to the next track, so a jump
    stops just before it. The volume of a player that the user opened is not remembered.
    """
    if action == "stop" and control.started is not None:
        note_place(cfg, control, before)
        control.started.terminate()
        return status(cfg) if started_players(cfg) else idle(cfg)
    if action == "next" and before.has_next is False:
        raise LastTrackError(before)
    if action == "previous" and _restarts(before):
        action = "seek"
    elif action == "previous" and before.has_previous is False:
        return before
    if action == "volume" and before.volume is None:
        raise MusicctlError(f"{control.name} has no volume control.")
    if action == "seek":
        if before.state == "stopped":
            raise MusicctlError(f"{control.name} plays nothing.")
        if not before.can_seek:
            raise MusicctlError(f"{control.name} cannot seek in this song.")
        end = max(0.0, before.duration - 1) if before.duration else float("inf")
        value = min(end, max(0.0, value + ((before.position or 0) if relative else 0)))
    now = carry_out(control, action, before, value)
    remember_controlled(cfg, control.name)
    note_place(cfg, control, now)
    if action == "volume" and control.started is not None:
        player_settings.update(cfg.state_dir, volume=now.volume)
    if now.state == "playing" and (action in ("resume", "next", "previous") or before.state != "playing"):
        pause_others(cfg, {control.pid})
    return now


def _restarts(now: Status) -> bool:
    """Whether `previous` goes to the beginning of the track, not to the one before it."""
    if not now.can_seek or now.position is None or now.state == "stopped":
        return False
    return now.position > RESTART_SECONDS or now.has_previous is False


def note_place(cfg: MusicConfig, control: Control, now: Status) -> None:
    """Keep the place in the list for `play --resume`; mpv does that itself."""
    if control.started is not None and control.started.player != "mpv":
        last_played.note(cfg.state_dir, now.file, now.position)


def carry_out(control: Control, action: str, before: Status, value: float = 0.0) -> Status:
    """Send `action` and return the status once the player has reacted. Raises `MusicctlError` if it does not."""
    control.send(action, value)
    return settled(control, action, before, value)


def settled(control: Control, action: str, before: Status, value: float = 0.0) -> Status:
    """
    The status once the player has reacted to `action`. Raises `MusicctlError` if it does not.

    `next`, `previous` and `jump` may lead to the same track again.
    """
    deadline = time.monotonic() + REACT_SECONDS
    while True:
        now = control.status()
        if _reacted(action, before, now, value):
            return now
        if time.monotonic() > deadline:
            break
        time.sleep(POLL_SECONDS)
    if action not in ("next", "previous", "jump"):
        raise MusicctlError(f"{control.name} did not react to {action}.")
    return now


def _everyone(cfg: MusicConfig) -> list[Control]:
    """Every known player, also of other libraries. An mpv is only seen when musicctl started it, or with mpv-mpris."""
    started = started_players(cfg, every_library=True)
    controls: list[Control] = [MpvControl(cfg, p) for p in started if p.player == "mpv"]
    try:
        controls += on_bus(cfg, "", started)
    except MusicctlError as exc:
        log.info("Of the players, only an mpv started by musicctl is seen. %s", exc)
    return controls


def anything_plays(cfg: MusicConfig) -> bool:
    """Whether a known player plays. One that does not answer counts as playing: nobody knows that it does not."""
    for control in _everyone(cfg):
        try:
            if control.status().state == "playing":
                return True
        except MusicctlError as exc:
            log.info("%s may be playing: %s", control.name, exc)
            return True
    return False


def pause_others(cfg: MusicConfig, keep: Collection[int] = ()) -> None:
    """
    Pause every known player that plays, so that two never sound at once; none is closed.

    One that cannot be paused is logged as a warning. An mpv is only seen when musicctl started it, for
    any library, or when it has the mpv-mpris plugin.

    Args:
        keep: `Control.pid` of players to leave alone.
    """
    for control in _everyone(cfg):
        if control.pid in keep:
            continue
        try:
            before = control.status()
            if before.state == "playing":
                carry_out(control, "pause", before)
                log.info("Paused %s.", control.name)
        except MusicctlError as exc:
            log.warning("%s may still be playing: %s", control.name, exc)

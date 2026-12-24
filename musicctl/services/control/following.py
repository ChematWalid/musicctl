"""What the player does, now and after every change."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from functools import partial
from pathlib import Path

from ...core.config import MusicConfig
from ...errors import MusicctlError
from ...platform.ipc import waits
from ...platform.media import bus_players, monitor
from .. import player_settings
from ..listening import SETTLE_SECONDS
from ..player import (
    started_players,
)
from ..player_settings import PlayerSettings
from .actions import note_place
from .mpv import NEW_PLAYER_SECONDS, MpvControl
from .players import find, idle
from .state import Control, Status

log = logging.getLogger("musicctl")


JUMP_SECONDS = 1.0
"""Players that count whole seconds are off by less."""
MPV_SETTLE_SECONDS = 0.05
"""mpv tells of a new song in several steps, one right after the other."""
LOOK_SECONDS = 5.0
"""VLC announces no seek while it is paused."""


def _changed(last: Status, now: Status, seconds: float) -> bool:
    """Whether more than the passing of `seconds` separates `now` from `last`, the state that was told."""
    return replace(last, position=None) != replace(now, position=None) or jumped(last, now, seconds)


def jumped(last: Status, now: Status, seconds: float) -> bool:
    """Whether the position is not where `seconds` of playing lead to."""
    if last.position is None or now.position is None:
        return last.position is not now.position
    expected = last.position + (seconds if last.state == "playing" else 0)
    return abs(now.position - expected) > JUMP_SECONDS


def _between_songs(found: tuple[Control, Status] | None) -> bool:
    """Whether an mpv of ours has left one song and not begun the next: it says so itself in a moment."""
    return found is not None and isinstance(found[0], MpvControl) and found[1].state == "stopped"


def follow(config: Callable[[], MusicConfig], stopped: threading.Event) -> Iterator[Status]:
    """
    `status`, now and after every change (track, state, seek, volume...), until `stopped` is set.

    The position alone advancing is no change. Signals of the bus and of mpv wake it. `config` is asked each
    time: the library may be somewhere else by then.
    """
    wakes: queue.SimpleQueue[float] = queue.SimpleQueue()
    ended = threading.Event()

    def wake(settle: float) -> None:
        wakes.put(settle)

    try:
        bus_players([])
        threading.Thread(target=monitor, args=(partial(wake, SETTLE_SECONDS), ended), daemon=True).start()
        bus = True
    except MusicctlError as exc:
        log.warning("Only mpv started by musicctl is followed. %s", exc)
        bus = False
    followed: set[Path] = set()
    told: Status | None = None
    told_at = 0.0
    try:
        while not stopped.is_set():
            cfg = config()
            started = started_players(cfg)
            for player in started:
                if player.player == "mpv" and player.folder not in followed and waits(player.socket):
                    watcher = partial(MpvControl(cfg, player).watch, partial(wake, MPV_SETTLE_SECONDS), ended)
                    threading.Thread(target=watcher, daemon=True).start()
            followed = {p.folder for p in started if p.player != "mpv" or waits(p.socket)}
            settings = player_settings.load(cfg.state_dir)
            found = find(cfg, bus=bus)
            now, read_at = found[1] if found else idle(cfg), time.monotonic()
            if not _between_songs(found) and (told is None or _changed(told, now, read_at - told_at)):
                if found:
                    note_place(cfg, *found)
                told, told_at = now, read_at
                yield now
            _wait(cfg, wakes, followed, settings, stopped)
    finally:
        ended.set()


def _wait(
    cfg: MusicConfig,
    wakes: queue.SimpleQueue[float],
    followed: set[Path],
    settings: PlayerSettings,
    stopped: threading.Event,
) -> None:
    """Until a signal, a player that starts or ends, other saved settings, or the next regular look."""
    deadline = time.monotonic() + LOOK_SECONDS
    while not stopped.is_set() and time.monotonic() < deadline:
        try:
            settle = wakes.get(timeout=NEW_PLAYER_SECONDS)
        except queue.Empty:
            others = {p.folder for p in started_players(cfg)} != followed
            if others or player_settings.load(cfg.state_dir) != settings:
                return
            continue
        stopped.wait(settle)
        while not wakes.empty():
            wakes.get_nowait()
        return

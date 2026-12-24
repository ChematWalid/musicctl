"""Playing a list, in this terminal or in the background."""

from __future__ import annotations

import logging
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from functools import partial
from typing import IO

from ...core.config import MusicConfig
from ...core.jobs import check_cancelled
from ...core.lock import library_lock
from ...errors import MusicctlError, UsageError
from ...platform.files import remove_tree
from ...platform.media import bus_players, session_bus
from ...platform.players import ONLY_MPV, STOPPED, read_output
from .. import last_played, player_settings
from ..place import Place
from ..player import (
    Started,
    require_installed,
    spawn,
    started_players,
    way_to_mpv,
)
from ..player_settings import PlayerSettings
from .actions import POLL_SECONDS, pause_others
from .players import control_of
from .state import Status

log = logging.getLogger("musicctl")


LOCK_FILENAME = "player.lock"
START_SECONDS = 10.0
BRIDGE = "musicctl.services.mpris_server"
"""It imports this package."""
BRIDGE_LOG = "media-keys.log"
"""Next to the folders of the players."""


def play(cfg: MusicConfig, player: str, place: Place, preview: bool = False) -> int:
    """
    Play `place` in this terminal, with every other player paused. Its shuffle mode is the one from now on.

    When `player stop` or another list ended it, that is no failure; 4 is what mpv says then.

    Args:
        preview: The songs are links (see `preview.py`).

    Returns:
        The player's exit code when it ends, 0 if it was stopped from elsewhere.
    """
    require_installed(player)
    pause_others(cfg)
    if not preview:
        player_settings.update(cfg.state_dir, shuffle=place.shuffle)
    settings = player_settings.load(cfg.state_dir)
    proc, started = spawn(cfg, player, place, settings, preview=preview)
    try:
        offer_media_keys(cfg, started)
        if player != "mpv":
            last_played.save(cfg.state_dir, place)
            threading.Thread(target=_tune_in, args=(cfg, started, place, settings), daemon=True).start()
        code = proc.wait()
        return 0 if code == STOPPED or (player == "mpv" and code == 4) else code
    except BaseException:
        started.kill()
        proc.wait()
        raise
    finally:
        remove_tree(started.folder, ignore_errors=True)


def offer_media_keys(cfg: MusicConfig, started: Started) -> None:
    """Put an mpv on the session bus, where the keys of the desktop go. The music never depends on it."""
    if started.player != "mpv":
        return
    if not session_bus():
        log.debug("No session bus: media keys do not reach the player.")
        return
    command = [sys.executable, "-m", BRIDGE, str(cfg.path or ""), str(started.folder)]
    try:
        with (started.folder.parent / BRIDGE_LOG).open("w", encoding="utf-8") as output:
            subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=output,
                start_new_session=True,
                cwd="/",
            )
    except OSError as exc:
        log.warning("Media keys do not reach the player: %s", exc)


def play_in_background(cfg: MusicConfig, player: str, place: Place) -> None:
    """
    Play like `play`, but without waiting for the end, instead of what musicctl played before.

    Without the bus nobody could control it, so that is found out first. What was set in the newest player
    counts.

    Raises:
        UsageError: If the player is not installed, or cannot be reached in the background.
        MusicctlError: If it plays nothing within `START_SECONDS`.
    """
    require_installed(player)
    if player != "mpv":
        if ONLY_MPV:
            raise UsageError(
                f"{player} cannot play in the background here, only mpv can.", action=way_to_mpv()
            )
        bus_players([])
    with (
        library_lock(cfg.state_dir, timeout=3 * START_SECONDS, filename=LOCK_FILENAME),
        tempfile.TemporaryFile() as output,
    ):
        replaced = started_players(cfg)
        pause_others(cfg, {p.pid for p in replaced})
        for old in reversed(replaced):
            _keep_settings(cfg, old)
            old.terminate()
        player_settings.update(cfg.state_dir, shuffle=place.shuffle)
        settings = player_settings.load(cfg.state_dir)
        proc, started = spawn(cfg, player, place, settings, output)
        try:
            wait_until_playing(cfg, proc, started, output)
        except BaseException:
            started.terminate()
            raise
        offer_media_keys(cfg, started)
        if player != "mpv":
            last_played.save(cfg.state_dir, place)
            _tune(cfg, started, place, settings)


def _keep_settings(cfg: MusicConfig, old: Started) -> None:
    """
    Save the volume and so on of a player that is about to end: the player itself may have changed them.

    VLC says that the volume is 0 when it plays nothing.
    """
    try:
        control = control_of(cfg, old)
        now = control.status() if control else Status()
    except MusicctlError as exc:
        log.info("%s", exc)
        return
    if now.state == "stopped":
        return
    found = {"volume": now.volume, "muted": now.muted, "repeat": now.repeat}
    player_settings.update(cfg.state_dir, **{k: v for k, v in found.items() if v is not None})


def _tune(cfg: MusicConfig, started: Started, place: Place, settings: PlayerSettings) -> None:
    """
    Set in a player that plays what only mpv takes when it starts.

    The list itself is in random order in any case.
    """
    control = control_of(cfg, started)
    if control is None:
        return
    steps: list[Callable[[], None]] = []
    if settings.volume is not None:
        steps.append(partial(control.send, "volume", settings.volume))
    if place.seconds:
        steps.append(partial(control.send, "seek", place.seconds))
    if settings.repeat is not None:
        steps.append(partial(control.set_mode, "repeat", settings.repeat))
    if settings.shuffle != "off":
        steps.append(partial(control.set_mode, "shuffle", "on"))
    for step in steps:
        try:
            step()
        except MusicctlError as exc:
            log.info("%s", exc)


def _tune_in(cfg: MusicConfig, started: Started, place: Place, settings: PlayerSettings) -> None:
    """`_tune` as soon as it plays."""
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline and started.alive:
        if _plays(_now(cfg, started)):
            return _tune(cfg, started, place, settings)
        time.sleep(POLL_SECONDS)


def _plays(now: Status) -> bool:
    return now.state == "playing" and (now.position or 0) > 0


def wait_until_playing(
    cfg: MusicConfig,
    proc: subprocess.Popen[bytes],
    started: Started,
    output: IO[bytes],
    ready: Callable[[Status], bool] = _plays,
    seconds: float = START_SECONDS,
) -> None:
    """
    Raises `MusicctlError` with the player's own words if it is not `ready` within `seconds`.

    mpv may be at the end already; the others always return 0. Without audio output, VLC goes on in silence.
    """
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        check_cancelled()
        code = proc.poll()
        if code is not None:
            if started.player == "mpv" and code == 0:
                return
            break
        if ready(_now(cfg, started)):
            if b"failed to create audio output" not in read_output(output):
                return
            break
        time.sleep(POLL_SECONDS)
    text = re.sub(r"(?m)^\[ipc_.*$|^\[[0-9a-f]+\] ", "", read_output(output).decode(errors="replace"))
    reason = " / ".join(list(dict.fromkeys(x.strip() for x in text.splitlines() if x.strip()))[-2:])
    raise MusicctlError(f"{started.player} did not start playing{f': {reason}' if reason else '.'}")


def _now(cfg: MusicConfig, started: Started) -> Status:
    try:
        control = control_of(cfg, started)
        return control.status() if control else Status()
    except MusicctlError:
        return Status()

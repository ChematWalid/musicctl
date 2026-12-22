"""
Controlling players and what they play now.

A player is reached over MPRIS, or over mpv's JSON IPC socket when musicctl started it in mpv
(mpv has no MPRIS without a plugin). Both are a `Control`; everything else is shared.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Collection, Iterator
from contextlib import closing
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import IO, Any, Literal, Protocol

from ..core.config import MusicConfig
from ..core.lock import library_lock
from ..errors import MusicctlError
from . import last_played, player_settings
from .last_played import Place
from .mpris import BUS_ERRORS, BusPlayer, bus_players, monitor, names_of, read_track
from .player import (
    PLAYERS,
    Started,
    last_controlled,
    remember_controlled,
    require_installed,
    spawn,
    started_players,
)
from .player_settings import PlayerSettings
from .watch import SETTLE_SECONDS, watched_players

log = logging.getLogger("musicctl")

LOCK_FILENAME = "player.lock"
START_SECONDS = 10.0
RESTART_SECONDS = 3.0  # later in a song, `previous` goes to its beginning
REACT_SECONDS = 2.0
IPC_TIMEOUT = 2.0
POLL_SECONDS = 0.05
NEW_PLAYER_SECONDS = 1.0  # nothing announces an mpv that musicctl has just started
JUMP_SECONDS = 1.5
LOOK_SECONDS = 5.0  # VLC announces no seek while it is paused

State = Literal["playing", "paused", "stopped"]
ACTIONS = ("pause", "resume", "toggle", "next", "previous", "seek", "volume", "stop")


@dataclass(frozen=True)
class Status:
    """What a player does; unknown values are None.

    Attributes:
        player: Short name (`mpv`, `vlc`...), None when no player runs.
        file: File name, when the track is in `Tracks/`.
        position: Seconds into the track, like `duration`.
        volume: 0 to 100.
        has_next: Whether `next` leads to another song, like `has_previous`.
    """

    player: str | None = None
    state: State = "stopped"
    artist: str | None = None
    title: str | None = None
    album: str | None = None
    file: str | None = None
    position: float | None = None
    duration: float | None = None
    volume: int | None = None
    can_seek: bool = False
    has_next: bool | None = None
    has_previous: bool | None = None

    @property
    def track(self) -> tuple[str | None, ...]:
        """Identity of the track."""
        return (self.file, self.artist, self.title, self.album)


class LastTrackError(MusicctlError):
    """`next` on the last track. Nothing went wrong, and the player goes on as `status` says."""

    def __init__(self, status: Status) -> None:
        super().__init__("This is the last track.")
        self.status = status


class Control(Protocol):
    """One running player."""

    @property
    def name(self) -> str:
        """Short name."""
        ...

    @property
    def started(self) -> Started | None:
        """Set when musicctl started it."""
        ...

    @property
    def pid(self) -> int:
        """Tells it apart from the other players."""
        ...

    def status(self) -> Status:
        """Its current state. Raises `MusicctlError` when it does not answer."""
        ...

    def send(self, action: str, value: float) -> None:
        """
        Ask for one of `ACTIONS`; `value` is the position in seconds or the volume (0 to 100).

        Raises:
            MusicctlError: If the player refuses or does not answer.
        """
        ...


def _status(
    cfg: MusicConfig,
    player: str | None,
    state: State,
    tags: tuple[str, str, str],
    path: str,
    times: tuple[float | None, float | None],
    volume: float | None,
    can_seek: bool,
) -> Status:
    """`Status` for what a player reports: `tags` are artist, title, album; `times` position, duration."""
    position, duration = times
    artist, title = names_of(tags[0], tags[1], path, cfg.tracks_dir)
    name = Path(path).name
    try:
        file = name if name and (cfg.tracks_dir / name).samefile(path) else None
    except OSError:
        file = None
    return Status(
        player,
        state,
        artist or None,
        title or name or None,
        tags[2] or None,
        file,
        None if position is None else round(position, 3),
        round(duration, 3) if duration else None,
        None if volume is None else min(100, max(0, round(volume))),
        can_seek,
    )


@dataclass(frozen=True)
class MprisControl:
    """A player on the session bus."""

    cfg: MusicConfig
    bus: BusPlayer
    started: Started | None

    @property
    def name(self) -> str:
        """Short name."""
        return self.bus.name

    @property
    def pid(self) -> int:
        """Its process, or the one musicctl started it with."""
        return self.started.pid if self.started else self.bus.pid

    def status(self) -> Status:
        """Its current state."""
        try:
            props = self.bus.properties()
            values = {name: p.get("data") for name, p in props.items()}
            track = read_track(props)
            position, volume = values.get("Position"), values.get("Volume")
            states: dict[Any, State] = {"Playing": "playing", "Paused": "paused"}
            now = _status(
                self.cfg,
                self.name,
                states.get(values.get("PlaybackStatus"), "stopped"),
                (track.artist, track.title, track.album),
                track.path,
                (None if position is None else max(0, position) / 1_000_000, track.microseconds / 1_000_000),
                None if volume is None else volume * 100,
                bool(values.get("CanSeek")),
            )
            return replace(now, has_next=values.get("CanGoNext"), has_previous=values.get("CanGoPrevious"))
        except BUS_ERRORS as exc:
            raise MusicctlError(f"{self.name} did not answer: {exc}") from exc

    def send(self, action: str, value: float) -> None:
        """Ask for `action`."""
        try:
            if action == "volume":
                self.bus.set_volume(value / 100)
                return
            props = self.bus.properties()
            if action == "seek":
                track_id = read_track(props).track_id
                if not track_id:
                    raise MusicctlError(f"{self.name} cannot seek in this track.")
                self.bus.call("SetPosition", "ox", track_id, str(int(value * 1_000_000)))
                return
            self.bus.call({"resume": "Play", "toggle": "PlayPause"}.get(action, action.title()))
        except BUS_ERRORS as exc:
            raise MusicctlError(f"{self.name} did not accept {action}: {exc}") from exc


MPV_COMMANDS: dict[str, tuple[Any, ...]] = {
    "pause": ("set_property", "pause", True),
    "resume": ("set_property", "pause", False),
    "toggle": ("cycle", "pause"),
    "next": ("playlist-next",),
    "previous": ("playlist-prev",),
}
PLACE = ("playlist-pos", "playlist-count", "loop-playlist")


@dataclass(frozen=True)
class MpvControl:
    """An mpv that musicctl started, over its JSON IPC socket."""

    cfg: MusicConfig
    started: Started
    name: str = "mpv"

    @property
    def pid(self) -> int:
        """The process musicctl started it with."""
        return self.started.pid

    def _ask(self, *commands: tuple[Any, ...]) -> list[dict[str, Any]]:
        """The reply to each command."""
        lines = [
            json.dumps({"command": command, "request_id": i}) for i, command in enumerate(commands, start=1)
        ]
        replies: dict[int, dict[str, Any]] = {}
        try:
            with closing(socket.socket(socket.AF_UNIX)) as connection:
                connection.settimeout(IPC_TIMEOUT)
                connection.connect(str(self.started.socket))
                connection.sendall(("\n".join(lines) + "\n").encode())
                with connection.makefile("rb") as received:
                    while len(replies) < len(commands):
                        line = received.readline()
                        if not line:
                            raise ConnectionError("it has quit")
                        message = json.loads(line)
                        if "event" not in message:
                            replies[message["request_id"]] = message
        except (OSError, ValueError) as exc:
            raise MusicctlError(f"mpv did not answer: {exc}") from exc
        return [replies[i] for i in sorted(replies)]

    def status(self) -> Status:
        """Its current state."""
        names = ("path", "pause", "metadata", "media-title", "time-pos", "duration", "volume", "seekable")
        replies = [r.get("data") for r in self._ask(*(("get_property", name) for name in (*names, *PLACE)))]
        path, pause, metadata, title, position, duration, volume, seekable, *place = replies
        tags = {key.lower(): str(value) for key, value in (metadata or {}).items()}
        if path is None:  # between two files
            return Status("mpv", volume=None if volume is None else round(volume))
        now = _status(
            self.cfg,
            self.name,
            "paused" if pause else "playing",
            (tags.get("artist", ""), tags.get("title") or str(title or ""), tags.get("album", "")),
            path,
            (position, duration),
            volume,
            bool(seekable),
        )
        index, tracks, loop = place
        if index is None or tracks is None:
            return now
        repeats = loop not in (None, False, "no", 1)  # `1`: once, as without it
        return replace(now, has_next=repeats or index + 1 < tracks, has_previous=repeats or index > 0)

    def send(self, action: str, value: float) -> None:
        """Ask for `action`."""
        command = {"seek": ("seek", value, "absolute"), "volume": ("set_property", "volume", value)}.get(
            action, MPV_COMMANDS.get(action)
        )
        assert command is not None
        error = self._ask(command)[0].get("error")
        if error != "success":
            if action in ("next", "previous"):
                raise MusicctlError(f"mpv has no {action} track.")
            raise MusicctlError(f"mpv did not accept {action}: {error}")

    def watch(self, wake: Callable[[], object], stopped: threading.Event) -> None:
        """Call `wake` for every change, until `stopped` or mpv ends."""
        names = ("path", "pause", "metadata", "duration", "volume", *PLACE)
        requests = [json.dumps({"command": ("observe_property", i, n)}) for i, n in enumerate(names, 1)]
        try:
            with closing(socket.socket(socket.AF_UNIX)) as connection:
                connection.connect(str(self.started.socket))
                connection.settimeout(NEW_PLAYER_SECONDS)
                connection.sendall(("\n".join(requests) + "\n").encode())
                while not stopped.is_set():
                    try:
                        if not connection.recv(65536):
                            break
                    except TimeoutError:
                        continue
                    wake()
        except OSError as exc:
            log.debug("mpv's events ended: %s", exc)
        wake()


def _controls(cfg: MusicConfig, name: str, bus: bool) -> Iterator[Control]:
    """Players called `name` (default: `[watch] players`), those musicctl started first."""
    started = [p for p in started_players(cfg) if name in ("", p.player)]
    mpvs = [MpvControl(cfg, p) for p in started if p.player == "mpv"]
    yield from mpvs
    if not bus or (mpvs and len(mpvs) == len(started)):
        return  # no need to ask the bus
    try:
        yield from sorted(_on_bus(cfg, name, started), key=lambda c: c.started is None)
    except MusicctlError as exc:
        log.warning("Only mpv started by musicctl can be controlled. %s", exc)


def _on_bus(cfg: MusicConfig, name: str, started: list[Started]) -> list[MprisControl]:
    """Players called `name` (default: all known ones) on the session bus. Raises `MusicctlError` without it."""
    found = {p.pid: p for p in bus_players([name] if name else watched_players(cfg) + list(PLAYERS))}
    controls = [
        MprisControl(cfg, p, next((s for s in started if s.owns(pid)), None)) for pid, p in found.items()
    ]
    # mpv-mpris: an mpv that musicctl started has its socket
    return [c for c in controls if c.started is None or c.started.player != "mpv"]


def _find(cfg: MusicConfig, name: str = "", bus: bool = True) -> tuple[Control, Status] | None:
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
    found = _find(cfg, name)
    return found[1] if found else Status()


def _reacted(action: str, before: Status, now: Status, target: float) -> bool:
    """Whether the player has carried out `action`."""
    match action:
        case "pause":
            return now.state != "playing"
        case "resume":
            return now.state == "playing"
        case "toggle":
            return now.state != before.state
        case "stop":
            return now.state == "stopped"
        case "volume":  # cliamp rounds to its own scale
            return now.volume != before.volume or abs((now.volume or 0) - target) <= 1
        case "seek":
            if now.position is None or before.position is None:
                return False
            off = abs(now.position - target)
            # Nearer to the target than to the old position, unless the two are the same place.
            moved = off <= abs(now.position - before.position) or abs(target - before.position) < 0.5
            return off <= REACT_SECONDS + 1 and moved
        case _:
            if now.position is None and before.position is not None:
                return False  # still loading: it could not seek, and may even name the old track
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
    found = _find(cfg, name)
    if found is None:
        raise MusicctlError(f"{name} is not running." if name else "No player is running.")
    control, before = found
    if action == "stop" and control.started is not None:
        _note(cfg, control, before)
        control.started.terminate()
        return Status()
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
            raise MusicctlError(f"{control.name} cannot seek in this track.")
        # At the very end, players go on to the next track.
        end = max(0.0, before.duration - 1) if before.duration else float("inf")
        value = min(end, max(0.0, value + ((before.position or 0) if relative else 0)))
    now = _carry_out(control, action, before, value)
    remember_controlled(cfg, control.name)
    _note(cfg, control, now)
    if action == "volume" and control.started is not None:  # not that of a player the user opened
        player_settings.save(cfg.state_dir, PlayerSettings(now.volume))
    if now.state == "playing" and (action in ("resume", "next", "previous") or before.state != "playing"):
        pause_others(cfg, {control.pid})
    return now


def _restarts(now: Status) -> bool:
    """Whether `previous` goes to the beginning of the track, not to the one before it."""
    if not now.can_seek or now.position is None or now.state == "stopped":
        return False
    return now.position > RESTART_SECONDS or now.has_previous is False


def _note(cfg: MusicConfig, control: Control, now: Status) -> None:
    """Keep the place in the list for `play --resume`; mpv does that itself."""
    if control.started is not None and control.started.player != "mpv":
        last_played.note(cfg.state_dir, now.file, now.position)


def last(cfg: MusicConfig) -> Status | None:
    """What `play --resume` would play, as a `Status` without a player (None: nothing)."""
    place = last_played.resumable(cfg.state_dir)
    if place is None:
        return None
    songs = place.songs()
    song = songs[place.position - 1]
    artist, separator, title = song.label.partition(" - ")
    now = _status(
        cfg,
        None,
        "stopped",
        (artist, title, "") if separator else ("", song.label, ""),
        song.path_str,
        (place.seconds, song.duration if song.duration > 0 else None),
        player_settings.load(cfg.state_dir).volume,
        False,
    )
    return replace(now, has_next=place.position < len(songs), has_previous=place.position > 1)


def _carry_out(control: Control, action: str, before: Status, value: float = 0.0) -> Status:
    """Send `action` and return the status once the player has reacted. Raises `MusicctlError` if it does not."""
    control.send(action, value)
    deadline = time.monotonic() + REACT_SECONDS
    while True:
        now = control.status()
        if _reacted(action, before, now, value):
            return now
        if time.monotonic() > deadline:
            break
        time.sleep(POLL_SECONDS)
    if action not in ("next", "previous"):  # those may lead to the same track again
        raise MusicctlError(f"{control.name} did not react to {action}.")
    return now


def pause_others(cfg: MusicConfig, keep: Collection[int] = ()) -> None:
    """
    Pause every known player that plays, so that two never sound at once; none is closed.

    One that cannot be paused is logged as a warning. An mpv is only seen when musicctl started it, for
    any library, or when it has the mpv-mpris plugin.

    Args:
        keep: `Control.pid` of players to leave alone.
    """
    started = started_players(cfg, every_library=True)
    controls: list[Control] = [MpvControl(cfg, p) for p in started if p.player == "mpv"]
    try:
        controls += _on_bus(cfg, "", started)
    except MusicctlError as exc:
        log.info("Only an mpv started by musicctl is paused. %s", exc)
    for control in controls:
        if control.pid in keep:
            continue
        try:
            before = control.status()
            if before.state == "playing":
                _carry_out(control, "pause", before)
                log.info("Paused %s.", control.name)
        except MusicctlError as exc:
            log.warning("%s may still be playing: %s", control.name, exc)


def play(cfg: MusicConfig, player: str, playlist: str, position: int = 1, seconds: float = 0.0) -> int:
    """
    Play the M3U text `playlist` in this terminal, with every other player paused.

    Args:
        position: Of the song to begin with, from 1.
        seconds: Where in that song.

    Returns:
        The player's exit code when it ends, 0 if it was stopped from elsewhere.
    """
    require_installed(player)
    pause_others(cfg)
    place, volume = Place(playlist, position, seconds), player_settings.load(cfg.state_dir).volume
    proc, started = spawn(cfg, player, place, volume)
    try:
        if player != "mpv":
            last_played.save(cfg.state_dir, place)
            threading.Thread(target=_tune_in, args=(cfg, started, place, volume), daemon=True).start()
        code = proc.wait()
        # `player stop` or another list ended it: no failure (4 is what mpv says then).
        return 0 if code == -signal.SIGTERM or (player == "mpv" and code == 4) else code
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    finally:
        shutil.rmtree(started.folder, ignore_errors=True)


def play_in_background(
    cfg: MusicConfig, player: str, playlist: str, position: int = 1, seconds: float = 0.0
) -> None:
    """
    Play like `play`, but without waiting for the end, instead of what musicctl played before.

    Raises:
        MusicctlError: If the player is not installed or plays nothing within `START_SECONDS`.
    """
    require_installed(player)
    if player != "mpv":
        bus_players([])  # without the bus nobody could control it
    place = Place(playlist, position, seconds)
    with (
        library_lock(cfg.state_dir, timeout=3 * START_SECONDS, filename=LOCK_FILENAME),
        tempfile.TemporaryFile() as output,
    ):
        replaced = started_players(cfg)
        pause_others(cfg, {p.pid for p in replaced})
        for old in replaced:
            _keep_volume(cfg, old)
            old.terminate()
        volume = player_settings.load(cfg.state_dir).volume
        proc, started = spawn(cfg, player, place, volume, output)
        try:
            _wait_until_playing(cfg, proc, started, output)
        except BaseException:
            started.terminate()
            raise
        if player != "mpv":
            last_played.save(cfg.state_dir, place)
            _tune(cfg, started, place, volume)


def _keep_volume(cfg: MusicConfig, old: Started) -> None:
    """Save the volume of a player that is about to end: it may have been changed in the player itself."""
    try:
        control = _control_of(cfg, old)
        now = control.status() if control else Status()
    except MusicctlError as exc:
        log.info("%s", exc)  # it has just quit
        return
    if now.volume is not None and now.state != "stopped":  # VLC says 0 when it plays nothing
        player_settings.save(cfg.state_dir, PlayerSettings(now.volume))


def _tune(cfg: MusicConfig, started: Started, place: Place, volume: int | None) -> None:
    """Set in a player that plays what only mpv takes when it starts."""
    try:
        control = _control_of(cfg, started)
        if control is not None and volume is not None:
            control.send("volume", volume)
        if control is not None and place.seconds:
            control.send("seek", place.seconds)
    except MusicctlError as exc:
        log.warning("%s", exc)


def _tune_in(cfg: MusicConfig, started: Started, place: Place, volume: int | None) -> None:
    """`_tune` as soon as it plays."""
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline and started.alive:
        if _is_playing(cfg, started):
            return _tune(cfg, started, place, volume)
        time.sleep(POLL_SECONDS)


def _wait_until_playing(
    cfg: MusicConfig, proc: subprocess.Popen[bytes], started: Started, output: IO[bytes]
) -> None:
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        code = proc.poll()
        if code is not None:
            if started.player == "mpv" and code == 0:  # already at the end; the others always return 0
                return
            break
        if _is_playing(cfg, started):
            # VLC goes on in silence.
            if b"failed to create audio output" not in _read(output):
                return
            break
        time.sleep(POLL_SECONDS)
    text = re.sub(r"(?m)^\[ipc_.*$|^\[[0-9a-f]+\] ", "", _read(output).decode(errors="replace"))
    reason = " / ".join(list(dict.fromkeys(x.strip() for x in text.splitlines() if x.strip()))[-2:])
    raise MusicctlError(f"{started.player} did not start playing{f': {reason}' if reason else '.'}")


def _read(output: IO[bytes]) -> bytes:
    # The player writes at the same file offset: never move it.
    return os.pread(output.fileno(), 1 << 20, 0)


def _control_of(cfg: MusicConfig, started: Started) -> Control | None:
    """How to reach `started` (None: not on the bus yet). Raises `MusicctlError` without a bus."""
    if started.player == "mpv":
        return MpvControl(cfg, started)
    bus = next((p for p in bus_players([started.player]) if started.owns(p.pid)), None)
    return MprisControl(cfg, bus, started) if bus else None


def _is_playing(cfg: MusicConfig, started: Started) -> bool:
    try:
        control = _control_of(cfg, started)
        now = control.status() if control else Status()
    except MusicctlError:  # still starting
        return False
    return now.state == "playing" and (now.position or 0) > 0


def _changed(last: Status, now: Status, seconds: float) -> bool:
    """Whether more than the passing of `seconds` separates two states."""
    if replace(last, position=None) != replace(now, position=None):
        return True
    if last.position is None or now.position is None:
        return last.position is not now.position
    expected = last.position + (seconds if last.state == "playing" else 0)
    return abs(now.position - expected) > JUMP_SECONDS


def follow(cfg: MusicConfig, stopped: threading.Event) -> Iterator[Status]:
    """
    `status`, now and after every change (track, state, seek, volume...), until `stopped` is set.

    The position alone advancing is no change. Signals of the bus and of mpv wake it.
    """
    wakes: queue.SimpleQueue[None] = queue.SimpleQueue()
    ended = threading.Event()

    def wake() -> None:
        wakes.put(None)

    try:
        bus_players([])
        threading.Thread(target=monitor, args=(wake, ended), daemon=True).start()
        bus = True
    except MusicctlError as exc:
        log.warning("Only mpv started by musicctl is followed. %s", exc)
        bus = False
    followed: set[Path] = set()
    last: Status | None = None
    read_at = 0.0
    try:
        while not stopped.is_set():
            started = started_players(cfg)
            for player in started:
                if player.player == "mpv" and player.folder not in followed and player.socket.exists():
                    watcher = partial(MpvControl(cfg, player).watch, wake, ended)
                    threading.Thread(target=watcher, daemon=True).start()
            followed = {p.folder for p in started if p.player != "mpv" or p.socket.exists()}
            found = _find(cfg, bus=bus)
            now, before, read_at = found[1] if found else Status(), read_at, time.monotonic()
            if last is None or _changed(last, now, read_at - before):
                if found:
                    _note(cfg, *found)
                yield now
            last = now
            _wait(cfg, wakes, followed, stopped)
    finally:
        ended.set()


def _wait(
    cfg: MusicConfig, wakes: queue.SimpleQueue[None], followed: set[Path], stopped: threading.Event
) -> None:
    """Until a signal, a player that starts or ends, or the next regular look."""
    deadline = time.monotonic() + LOOK_SECONDS
    while not stopped.is_set() and time.monotonic() < deadline:
        try:
            wakes.get(timeout=NEW_PLAYER_SECONDS)
        except queue.Empty:
            if {p.folder for p in started_players(cfg)} != followed:
                return
            continue
        stopped.wait(SETTLE_SECONDS)
        while not wakes.empty():
            wakes.get_nowait()
        return

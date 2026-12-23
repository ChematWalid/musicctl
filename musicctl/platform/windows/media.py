"""
Players of any origin, from the media controls of Windows, with the names and values of MPRIS.

Windows does not tell which process a player is, nor does it let anybody set a player's volume.
"""

from __future__ import annotations

import logging
import sys
import threading
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from winrt.windows.media.control import GlobalSystemMediaTransportControlsSession as Session
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionMediaProperties as Properties

from ...errors import MusicctlError
from . import players

assert sys.platform == "win32"

log = logging.getLogger("musicctl")

BUS_PREFIX = "org.mpris.MediaPlayer2."
OBJECT = "/org/mpris/MediaPlayer2"
OWN_NAME = f"{BUS_PREFIX}musicctl"
INTERFACE = "org.mpris.MediaPlayer2.Player"
BUS_ERRORS = (OSError, ValueError, TypeError, AttributeError, LookupError)

STATES = {4: "Playing", 5: "Paused"}
LOOPS = ("None", "Track", "Playlist")
MICROSECOND = timedelta(microseconds=1)
TICKS = 10
"""In a microsecond; Windows counts in these."""
LOOK_SECONDS = 1.0

CALLS: dict[str, Callable[[Session], Any]] = {
    "Play": lambda session: session.try_play_async(),
    "Pause": lambda session: session.try_pause_async(),
    "PlayPause": lambda session: session.try_toggle_play_pause_async(),
    "Next": lambda session: session.try_skip_next_async(),
    "Previous": lambda session: session.try_skip_previous_async(),
    "Stop": lambda session: session.try_stop_async(),
}


@dataclass(frozen=True)
class BusPlayer:
    """One player.

    Attributes:
        name: Short name (`mpv`, `spotify`...).
        pid: A number of its own. It is no process.
        connection: What Windows calls the program, and which of several players of that program it is.
    """

    name: str
    pid: int
    connection: tuple[str, int]

    def properties(self) -> dict[str, Any]:
        """
        What it plays, named and valued as in MPRIS: `{"Name": {"data"}}`. Raises one of `BUS_ERRORS`.

        The position is only told now and then, so the time since is added.
        """
        session = self._session()
        info, song = session.get_playback_info(), _song(session)
        controls, times = info.controls, session.get_timeline_properties()
        state = STATES.get(int(info.playback_status), "Stopped")
        length = times.end_time - times.start_time
        position = times.position
        if state == "Playing" and length:
            position = min(length, position + (datetime.now(UTC) - times.last_updated_time))
        song_data = {
            "mpris:trackid": "\n".join((song.title, song.artist, song.album_title)),
            "mpris:length": length // MICROSECOND,
            "xesam:title": song.title,
            "xesam:artist": song.artist,
            "xesam:album": song.album_title,
        }
        repeat = info.auto_repeat_mode
        values = {
            "PlaybackStatus": state,
            "Metadata": {name: {"data": value} for name, value in song_data.items()},
            "Position": position // MICROSECOND,
            "CanSeek": controls.is_playback_position_enabled,
            "CanGoNext": controls.is_next_enabled,
            "CanGoPrevious": controls.is_previous_enabled,
            "Shuffle": info.is_shuffle_active,
            "LoopStatus": None if repeat is None else LOOPS[int(repeat)],
        }
        return {name: {"data": value} for name, value in values.items()}

    def call(self, method: str, *signature_and_args: str) -> None:
        """Call a method of MPRIS. Raises one of `BUS_ERRORS`."""
        session = self._session()
        if method == "SetPosition":
            asked = session.try_change_playback_position_async(int(signature_and_args[-1]) * TICKS)
        else:
            asked = CALLS[method](session)
        _agreed(asked)

    def set_volume(self, volume: float) -> None:
        """Raises one of `BUS_ERRORS`: Windows has nothing for this."""
        raise OSError("Windows sets the volume of a player only in the player itself")

    def set_property(self, name: str, signature: str, value: str) -> None:
        """Set a property of MPRIS. Raises one of `BUS_ERRORS`."""
        session = self._session()
        if name == "Shuffle":
            _agreed(session.try_change_shuffle_active_async(value == "true"))
        else:
            _agreed(session.try_change_auto_repeat_mode_async(_repeat_mode(value)))

    def _session(self) -> Session:
        program, which = self.connection
        found = [s for s in _sessions() if s.source_app_user_model_id == program]
        if which >= len(found):
            raise LookupError("it has ended")
        return found[which]


def _song(session: Session) -> Properties:
    """What is known of its song. Raises `LookupError` when it has none."""
    song = session.try_get_media_properties_async().get()
    if song is None:
        raise LookupError("it has no song")
    return song


def _repeat_mode(loop: str) -> Any:
    from winrt.windows.media import MediaPlaybackAutoRepeatMode

    return MediaPlaybackAutoRepeatMode(LOOPS.index(loop))


def _agreed(asked: Any) -> None:
    """Wait for what a player was asked. Raises `OSError` when it does not do it."""
    if not asked.get():
        raise OSError("it does not do that now")


def _sessions() -> list[Session]:
    return list(Manager.request_async().get().get_sessions())


def _name(program: str) -> str:
    """The short name of `C:\\...\\mpv.exe`, `Spotify.exe` or `Some.App_1234!Player`."""
    return program.rpartition("\\")[2].rpartition("!")[2].lower().removesuffix(".exe")


def session_bus() -> str:
    """Address of the session bus: there is none. The media keys reach mpv without us."""
    return ""


def bus_players(names: list[str]) -> list[BusPlayer]:
    """
    The running players in `names`. Raises `MusicctlError` when Windows does not tell.

    An mpv that musicctl started is reached, and listed, without the media controls.

    The number is negative, which no process has.

    shortcut: while ours runs, no other mpv is seen; ask for the process once Windows tells it.
    """
    try:
        programs = [session.source_app_user_model_id for session in _sessions()]
        ours = "mpv" in names and players.any_alive()
    except OSError as exc:
        raise MusicctlError(f"The media controls of Windows do not answer: {exc}") from exc
    found = []
    for i, program in enumerate(programs):
        which = programs[:i].count(program)
        if (name := _name(program)) in names and not (name == "mpv" and ours):
            number = -1 - zlib.crc32(f"{program} {which}".encode())
            found.append(BusPlayer(name, number, (program, which)))
    return found


def _what_plays() -> list[tuple[Any, ...]]:
    """What changes when a player does something, but not while it just plays."""
    found: list[tuple[Any, ...]] = []
    for session in _sessions():
        info, song = session.get_playback_info(), _song(session)
        state = info.playback_status, info.is_shuffle_active, info.auto_repeat_mode
        found.append((session.source_app_user_model_id, *state, song.title, song.artist))
    return found


def monitor(wake: Callable[[], object], stopped: threading.Event) -> None:
    """
    Call `wake` for every change of a player, until `stopped`.

    shortcut: looks once a second, which finds no seek; subscribe to the events if that is too late.
    """
    before: list[tuple[Any, ...]] = []
    while not stopped.wait(LOOK_SECONDS):
        try:
            now = _what_plays()
        except BUS_ERRORS as exc:
            log.debug("The media controls did not answer: %s", exc)
            continue
        if now != before:
            wake()
        before = now

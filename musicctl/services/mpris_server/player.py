"""
The part of MPRIS that plays: what programs on the session bus can read and ask.

It is without `from __future__ import annotations`: dbus-fast reads the signatures, and cannot read "None".
"""

import asyncio
import logging
import random
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from dbus_fast import DBusError, ErrorType, PropertyAccess, Variant
from dbus_fast.annotations import (
    DBusBool,
    DBusDict,
    DBusDouble,
    DBusInt64,
    DBusObjectPath,
    DBusStr,
)
from dbus_fast.service import ServiceInterface, dbus_method, dbus_property, dbus_signal

from ...core.config import MusicConfig
from ...download.providers import VIDEO_ID
from ...errors import MusicctlError
from ...platform.media import INTERFACE
from ..control import LastTrackError, MpvControl, Status, act_on, jumped
from ..control.mpris import LOOPS
from ..covers import covers
from ..modes import set_mode_of
from ..shuffle import plain
from ..suggestions import picture
from .translation import SECOND, to_mpris

log = logging.getLogger("musicctl")

READ = PropertyAccess.READ


class Player(ServiceInterface):
    """`org.mpris.MediaPlayer2.Player` for one mpv. Commands do what `musicctl player` does."""

    def __init__(self, cfg: MusicConfig, control: MpvControl) -> None:
        """`turn` lets one command after the other through."""
        super().__init__(INTERFACE)
        self.cfg, self.control = cfg, control
        self.turn = asyncio.Lock()
        self.values = to_mpris(Status(), cfg.tracks_dir)
        self._last, self._known_at = Status(), 0.0
        self._art: Path | None = None

    async def refresh(self) -> None:
        """Read mpv, and announce what has changed. Between two songs, nothing is told."""
        try:
            now = await asyncio.to_thread(self.control.status)
        except MusicctlError as exc:
            log.debug("%s", exc)
            return
        if now.state == "stopped":
            return
        if (now.file, now.url) != (self._last.file, self._last.url):
            self._art = await asyncio.to_thread(self._cover, now)
        last, read_at = self._last, time.monotonic()
        same = now.track == last.track
        seeked = same and jumped(last, now, read_at - self._known_at)
        if seeked or not same or now.state != last.state:
            self._last, self._known_at = now, read_at
        values = to_mpris(now, self.cfg.tracks_dir, self._art)
        changed = {name: value for name, value in values.items() if value != self.values[name]}
        self.values = values
        if changed:
            self.emit_properties_changed(changed)
        if seeked:
            self.seeked(now.position or 0.0)

    def _cover(self, now: Status) -> Path | None:
        if now.url:
            return picture(self.cfg.state_dir, now.url[-VIDEO_ID:])
        try:
            return covers(self.cfg, [now.file])[0] if now.file else None
        except (MusicctlError, OSError) as exc:
            log.warning("No cover: %s", exc)
            return None

    async def _do(self, work: Callable[[Status], object]) -> None:
        """Do `work` with the present status. MPRIS wants no error for what cannot be done."""
        async with self.turn:
            try:
                await asyncio.to_thread(lambda: work(self.control.status()))
            except LastTrackError:
                pass
            except MusicctlError as exc:
                raise DBusError(ErrorType.FAILED, str(exc)) from exc

    async def act(self, action: str, value: float = 0.0, relative: bool = False) -> None:
        """One of `control.ACTIONS`."""
        await self._do(lambda now: act_on(self.cfg, self.control, now, action, value, relative))

    async def _set_mode(self, mode: str, value: str) -> None:
        def draw(_mode: object, songs: Any) -> list[int]:
            """MPRIS knows no smart order."""
            return plain(len(songs), random.Random())

        await self._do(lambda now: set_mode_of(self.cfg, self.control, now, mode, value, draw))

    @dbus_method("Play")
    async def play(self) -> None:
        """Go on."""
        await self.act("resume")

    @dbus_method("Pause")
    async def pause(self) -> None:
        """Pause."""
        await self.act("pause")

    @dbus_method("PlayPause")
    async def play_pause(self) -> None:
        """Pause or go on."""
        await self.act("toggle")

    @dbus_method("Next")
    async def next(self) -> None:
        """The next song; on the last one, nothing."""
        await self.act("next")

    @dbus_method("Previous")
    async def previous(self) -> None:
        """The beginning of the song, or the song before."""
        await self.act("previous")

    @dbus_method("Stop")
    async def stop(self) -> None:
        """End the player, and with it this process; `musicctl play --resume` goes on."""
        await self.act("stop")

    @dbus_method("Seek")
    async def seek(self, offset: DBusInt64) -> None:
        """Go so far forward, or back."""
        await self.act("seek", offset / SECOND, relative=True)

    @dbus_method("SetPosition")
    async def set_position(self, track: DBusObjectPath, position: DBusInt64) -> None:
        """Go to `position`, unless another song plays by now or it is not that long."""
        meta = self.values["Metadata"]
        length = meta["mpris:length"].value if "mpris:length" in meta else position
        if track == meta["mpris:trackid"].value and 0 <= position <= length:
            await self.act("seek", position / SECOND)

    @dbus_signal("Seeked")
    def seeked(self, seconds: float) -> DBusInt64:
        """The position is another one than the time that passed explains."""
        return round(seconds * SECOND)

    @dbus_property(READ, "Position")
    async def position(self) -> DBusInt64:
        """Where the song is now."""
        try:
            now = await asyncio.to_thread(self.control.status)
        except MusicctlError as exc:
            raise DBusError(ErrorType.FAILED, str(exc)) from exc
        return round((now.position or 0.0) * SECOND)

    @dbus_property(name="Volume")
    def volume(self) -> DBusDouble:
        """1.0 is 100 %."""
        return float(self.values["Volume"])

    @volume.setter
    async def set_volume(self, volume: DBusDouble) -> None:
        """Set it, from 0.0 to 1.0."""
        await self.act("volume", round(min(1.0, max(0.0, volume)) * 100))

    @dbus_property(name="Shuffle")
    def shuffle(self) -> DBusBool:
        """Whether the order is random, also a smart one."""
        return bool(self.values["Shuffle"])

    @shuffle.setter
    async def set_shuffle(self, shuffle: DBusBool) -> None:
        """Turn it on or off. A smart order that is on stays."""
        if shuffle != self.values["Shuffle"]:
            await self._set_mode("shuffle", "on" if shuffle else "off")

    @dbus_property(name="LoopStatus")
    def loop_status(self) -> DBusStr:
        """`None`, `Track` or `Playlist`."""
        return str(self.values["LoopStatus"])

    @loop_status.setter
    async def set_loop_status(self, name: DBusStr) -> None:
        """Repeat nothing, the song or the list."""
        if name not in LOOPS:
            raise DBusError(ErrorType.INVALID_ARGS, f"LoopStatus is {', '.join(LOOPS)}, not {name!r}")
        await self._set_mode("repeat", LOOPS[name])

    @dbus_property(READ, "PlaybackStatus")
    def playback_status(self) -> DBusStr:
        """`Playing`, `Paused` or `Stopped`."""
        return str(self.values["PlaybackStatus"])

    @dbus_property(READ, "Metadata")
    def metadata(self) -> DBusDict:
        """The song."""
        found: dict[str, Variant] = self.values["Metadata"]
        return found

    @dbus_property(READ, "CanGoNext")
    def can_go_next(self) -> DBusBool:
        """Whether there is a next song."""
        return bool(self.values["CanGoNext"])

    @dbus_property(READ, "CanGoPrevious")
    def can_go_previous(self) -> DBusBool:
        """Whether `Previous` does something."""
        return bool(self.values["CanGoPrevious"])

    @dbus_property(READ, "CanPlay")
    def can_play(self) -> DBusBool:
        """Whether there is a song."""
        return bool(self.values["CanPlay"])

    @dbus_property(READ, "CanPause")
    def can_pause(self) -> DBusBool:
        """Whether there is a song."""
        return bool(self.values["CanPause"])

    @dbus_property(READ, "CanSeek")
    def can_seek(self) -> DBusBool:
        """Whether the position can be set."""
        return bool(self.values["CanSeek"])

    @dbus_property(READ, "CanControl")
    def can_control(self) -> DBusBool:
        """Always."""
        return True

    @dbus_property(READ, "Rate")
    def rate(self) -> DBusDouble:
        """Songs play at their own speed, as the two limits say."""
        return 1.0

    @dbus_property(READ, "MinimumRate")
    def minimum_rate(self) -> DBusDouble:
        """See `rate`."""
        return 1.0

    @dbus_property(READ, "MaximumRate")
    def maximum_rate(self) -> DBusDouble:
        """See `rate`."""
        return 1.0

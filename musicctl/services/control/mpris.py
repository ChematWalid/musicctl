"""Players on the session bus."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from ...core.config import MusicConfig
from ...errors import MusicctlError
from ...platform.media import BUS_ERRORS, BusPlayer
from .. import last_played
from ..mpris import read_track
from ..place import Shuffle
from ..player import (
    Started,
    way_to_mpv,
)
from ..player_settings import Repeat
from .state import State, Status, status_of

PLAIN_SHUFFLES: tuple[Shuffle, ...] = ("off", "on")
"""The smart order is musicctl's own."""
LOOPS: dict[str, Repeat] = {"None": "off", "Playlist": "all", "Track": "one"}
"""MPRIS's names."""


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
            now = status_of(
                self.cfg,
                self.name,
                states.get(values.get("PlaybackStatus"), "stopped"),
                (track.artist, track.title, track.album),
                track.path,
                (None if position is None else max(0, position) / 1_000_000, track.microseconds / 1_000_000),
                None if volume is None else volume * 100,
                bool(values.get("CanSeek")),
            )
            shuffled: dict[Any, Shuffle] = {True: "on", False: "off"}
            return replace(
                now,
                has_next=values.get("CanGoNext"),
                has_previous=values.get("CanGoPrevious"),
                shuffle=shuffled.get(values.get("Shuffle")),
                shuffle_modes=PLAIN_SHUFFLES if values.get("Shuffle") in shuffled else (),
                repeat=LOOPS.get(values.get("LoopStatus", "")),
                source=last_played.source(self.cfg.state_dir) if self.started else None,
            )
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
                    raise MusicctlError(f"{self.name} cannot seek in this song.")
                self.bus.call("SetPosition", "ox", track_id, str(int(value * 1_000_000)))
                return
            self.bus.call({"resume": "Play", "toggle": "PlayPause"}.get(action, action.title()))
        except BUS_ERRORS as exc:
            raise MusicctlError(f"{self.name} did not accept {action}: {exc}") from exc

    def set_mode(self, mode: str, value: str) -> None:
        """Set `mode` to `value`."""
        try:
            if mode == "repeat":
                self.bus.set_property("LoopStatus", "s", next(k for k, v in LOOPS.items() if v == value))
            elif mode == "shuffle" and value != "smart":
                self.bus.set_property("Shuffle", "b", "true" if value == "on" else "false")
            else:
                what = "Smart shuffle" if mode == "shuffle" else "Mute"
                raise MusicctlError(f"{what} needs mpv.", action=way_to_mpv())
        except BUS_ERRORS as exc:
            raise MusicctlError(f"{self.name} cannot do this: {exc}") from exc

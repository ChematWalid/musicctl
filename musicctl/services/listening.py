"""What is really listened to: "now playing" and "played", from what players report over time."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from ..core.config import MusicConfig
from ..errors import SettingError
from ..history import Play
from ..history.mpris import MPRIS
from ..history.scrobble import eligible
from ..platform.media import BUS_ERRORS, bus_players
from .mpris import names_of, read_track
from .player import PLAYERS

log = logging.getLogger("musicctl")


ANNOUNCE_SECONDS = 3.0
"""Skipping through tracks announces nothing."""
MAX_NEEDED = 240.0
SETTLE_SECONDS = 0.2
"""Players announce a new track in several signals."""


@dataclass(frozen=True)
class Playback:
    """What one player reports.

    Attributes:
        player: Short name (`mpv`, `vlc`...).
        track_id: The player's own track id.
        position: Seconds into the track.
    """

    player: str
    artist: str
    title: str
    path: str = ""
    track_id: str = ""
    duration: int = 0
    playing: bool = True
    position: float = 0.0

    @property
    def track(self) -> tuple[str, ...]:
        """Identity of the track; length and cover often arrive later and do not change it."""
        return (self.track_id, self.path, self.artist, self.title)


def watched_players(cfg: MusicConfig) -> list[str]:
    """`[watch] players`, by default those `musicctl play` knows (not browsers: they also play videos)."""
    names = cfg.section("watch").get("players", list(PLAYERS))
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise SettingError("watch.players", "must be a list of player names")
    return names


def to_playback(player: str, props: dict[str, Any], tracks_dir: Path) -> Playback | None:
    """Playback for MPRIS player properties; None when stopped or when it is not a known song."""
    status = props.get("PlaybackStatus", {}).get("data")
    if status not in ("Playing", "Paused"):
        return None
    track = read_track(props)
    artist, title = names_of(track.artist, track.title, track.path, tracks_dir)
    if not (artist and title):
        return None
    return Playback(
        player,
        artist,
        title,
        track.path,
        track.track_id,
        track.microseconds // 1_000_000,
        status == "Playing",
        int(props.get("Position", {}).get("data") or 0) / 1_000_000,
    )


def read_players(names: list[str], tracks_dir: Path) -> dict[int, Playback]:
    """
    Process id -> playback of every running player in `names`.

    Raises:
        MusicctlError: If the session bus cannot be read.
    """
    found: dict[int, Playback] = {}
    for player in bus_players(names):
        if player.pid in found:
            continue
        try:
            playback = to_playback(player.name, player.properties(), tracks_dir)
        except BUS_ERRORS as exc:
            log.info("%s did not answer: %s", player.name, exc)
            continue
        if playback is not None:
            found[player.pid] = playback
    return found


@dataclass
class Listen:
    """
    Listening time of one track in one player.

    Attributes:
        since: Monotonic time up to which `heard` is counted, while playing.
    """

    state: Playback
    started: datetime | None = None
    heard: float = 0.0
    since: float | None = None
    announced: bool = False
    counted: bool = False

    @property
    def play(self) -> Play:
        """The play this listen becomes."""
        s = self.state
        started = self.started or datetime.now(UTC)
        return Play(started, s.artist, s.title, s.path, s.duration, s.player)

    @property
    def ended(self) -> Event:
        """The end of a listen that was counted."""
        return "end", replace(self.play, heard=round(self.heard))

    def next_mark(self) -> float:
        """
        Listening time at which something happens next (infinite: nothing will).

        After more than a whole track, it is on repeat.
        """
        if not self.announced:
            return ANNOUNCE_SECONDS
        duration = self.state.duration
        if self.counted:
            return duration or float("inf")
        if not eligible(self.play):
            return float("inf")
        return min(duration / 2, MAX_NEEDED) if duration else MAX_NEEDED


Event = tuple[Literal["now", "play", "end"], Play]
"""`end` follows a `play` when its song is over: only then it is known how long it was `heard`."""


@dataclass
class Tracker:
    """
    Turns snapshots of the players into "now playing", "played" and "ended" events.

    Attributes:
        recorded: Tells when a listen first seen in mid-track began, if it was already counted
            (after a restart of the watcher, or when the player returns to the track).
    """

    recorded: Callable[[Playback], datetime | None] = lambda state: None
    listens: dict[int, Listen] = field(default_factory=dict)

    def update(self, states: dict[int, Playback], now: float) -> list[Event]:
        """Account for the time up to `now` (monotonic), then take over the new `states`."""
        events: list[Event] = []
        for key, listen in list(self.listens.items()):
            if listen.since is not None:
                listen.heard += now - listen.since
                listen.since = now
            events += self._advance(listen)
            if key not in states or states[key].track != listen.state.track:
                events += [listen.ended] if listen.counted else []
                del self.listens[key]
        for key, state in states.items():
            known = self.listens.get(key)
            if known is None:
                known = self.listens[key] = Listen(state)
                if state.position > ANNOUNCE_SECONDS and (began := self.recorded(state)):
                    known.started, known.heard, known.counted = began, state.position, True
            known.state = state
            known.since = now if state.playing else None
            if state.playing and known.started is None:
                known.started = datetime.now(UTC)
        return events

    def _advance(self, listen: Listen) -> list[Event]:
        events: list[Event] = []
        while listen.heard >= (mark := listen.next_mark()):
            if not listen.announced:
                listen.announced = True
                events.append(("now", listen.play))
            elif not listen.counted:
                listen.counted = True
                events.append(("play", listen.play))
            else:
                events.append(("end", replace(listen.play, heard=round(mark))))
                listen.heard -= mark
                listen.started, listen.counted = datetime.now(UTC), False
        return events

    def due(self) -> float:
        """Seconds of playback until the next event (infinite when nothing plays)."""
        marks = [x.next_mark() - x.heard for x in self.listens.values() if x.since is not None]
        return max(0.0, min(marks, default=float("inf")))


def recorded_before(cfg: MusicConfig) -> Callable[[Playback], datetime | None]:
    """When the play of this track began that was recorded since its current playback began."""

    def check(state: Playback) -> datetime | None:
        began = datetime.now(UTC) - timedelta(seconds=state.position)
        song = (state.player, state.artist, state.title)
        plays = MPRIS.plays(cfg, since=began)
        return next((p.played_at for p in reversed(plays) if (p.player, p.artist, p.title) == song), None)

    return check

"""
Live scrobbling: follows MPRIS players on the session bus and records what is really listened to.

`busctl monitor` reports that something changed; the state of every player is then read again
in full, so a missed or odd signal cannot leave wrong data behind. A play counts after half
the track or 4 minutes of listening; pauses and skipped parts are not listening.
"""

from __future__ import annotations

import json
import logging
import queue
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

from ..core.config import MusicConfig
from ..core.lock import library_lock
from ..core.signals import on_stop
from ..errors import MusicctlError
from ..history import HISTORY, Play
from ..history.mpris import MPRIS, NAME
from ..history.scrobble import announce, eligible, scrobble, targets
from .player import PLAYERS

log = logging.getLogger("musicctl")

LOCK_FILENAME = "watch.lock"
BUS_PREFIX = "org.mpris.MediaPlayer2."
BUSCTL = ("busctl", "--user", "--json=short")
CHANGES = (
    "type='signal',path='/org/mpris/MediaPlayer2'",
    "type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',"
    "arg0namespace='org.mpris.MediaPlayer2'",
)
CALL_TIMEOUT = 5
SETTLE_SECONDS = 0.2  # players announce a new track in several signals
RESYNC_SECONDS = 30.0
ANNOUNCE_SECONDS = 3.0  # skipping through tracks announces nothing
MAX_NEEDED = 240.0
RETRY_SECONDS = 60.0
MAX_RETRY_SECONDS = 1800.0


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


def _busctl(*args: str) -> Any:
    proc = subprocess.run([*BUSCTL, *args], capture_output=True, text=True, check=False, timeout=CALL_TIMEOUT)
    if proc.returncode != 0:
        raise OSError(proc.stderr.strip() or f"busctl exited with {proc.returncode}")
    return json.loads(proc.stdout)


def to_playback(player: str, props: dict[str, Any], tracks_dir: Path) -> Playback | None:
    """Playback for MPRIS player properties; None when stopped or when it is not a known song."""
    status = props.get("PlaybackStatus", {}).get("data")
    meta = {k: v.get("data") for k, v in props.get("Metadata", {}).get("data", {}).items()}
    if status not in ("Playing", "Paused"):
        return None
    artist, title = meta.get("xesam:artist") or "", str(meta.get("xesam:title") or "")
    if isinstance(artist, list):
        artist = ", ".join(a for a in artist if a)
    url = urlsplit(str(meta.get("xesam:url") or ""))
    path = unquote(url.path) if url.scheme == "file" else ""
    if not (artist and title) and path and (tracks_dir / Path(path).name).is_file():
        artist, _, title = Path(path).stem.partition(" - ")
    if not (artist and title):
        return None
    return Playback(
        player,
        str(artist),
        title,
        path,
        str(meta.get("mpris:trackid") or ""),
        int(meta.get("mpris:length") or 0) // 1_000_000,
        status == "Playing",
        int(props.get("Position", {}).get("data") or 0) / 1_000_000,
    )


def read_players(names: list[str], tracks_dir: Path) -> dict[int, Playback]:
    """
    Process id -> playback of every running player in `names`.

    Keyed by process because one VLC owns several names, even on several connections.

    Raises:
        OSError, ValueError, subprocess.SubprocessError: If the session bus cannot be read.
    """
    found = {}
    for row in _busctl("--acquired", "list"):
        name, process = row["name"], row["pid"]
        player = name.removeprefix(BUS_PREFIX).split(".")[0]
        if not name.startswith(BUS_PREFIX) or player not in names or process in found:
            continue
        try:
            reply = _busctl(
                "--auto-start=no",
                "call",
                row["connection"],
                "/org/mpris/MediaPlayer2",
                "org.freedesktop.DBus.Properties",
                "GetAll",
                "s",
                "org.mpris.MediaPlayer2.Player",
            )
            playback = to_playback(player, reply["data"][0], tracks_dir)
        except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
            log.info("%s did not answer: %s", player, exc)  # usually it has just quit
            continue
        if playback is not None:
            found[process] = playback
    return found


@dataclass
class Listen:
    """Listening time of one track in one player."""

    state: Playback
    started: datetime | None = None
    heard: float = 0.0
    since: float | None = None  # monotonic time up to which `heard` is counted, while playing
    announced: bool = False
    counted: bool = False

    @property
    def play(self) -> Play:
        """The play this listen becomes."""
        s = self.state
        started = self.started or datetime.now(UTC)
        return Play(started, s.artist, s.title, s.path, s.duration, s.player)

    def next_mark(self) -> float:
        """Listening time at which something happens next (infinite: nothing will)."""
        if not self.announced:
            return ANNOUNCE_SECONDS
        duration = self.state.duration
        if self.counted:  # more than a whole track: it is on repeat
            return duration or float("inf")
        if not eligible(self.play):
            return float("inf")
        return min(duration / 2, MAX_NEEDED) if duration else MAX_NEEDED


Event = tuple[Literal["now", "play"], Play]


@dataclass
class Tracker:
    """
    Turns snapshots of the players into "now playing" and "played" events.

    Attributes:
        recorded: Tells whether a listen first seen in mid-track was already counted
            (after a restart of the watcher, or when the player returns to the track).
    """

    recorded: Callable[[Playback], bool] = lambda state: False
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
                del self.listens[key]
        for key, state in states.items():
            known = self.listens.get(key)
            if known is None:
                known = self.listens[key] = Listen(state)
                if state.position > ANNOUNCE_SECONDS and self.recorded(state):
                    known.heard, known.counted = state.position, True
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
                listen.heard -= mark
                listen.started, listen.counted = datetime.now(UTC), False
        return events

    def due(self) -> float:
        """Seconds of playback until the next event (infinite when nothing plays)."""
        marks = [x.next_mark() - x.heard for x in self.listens.values() if x.since is not None]
        return max(0.0, min(marks, default=float("inf")))


def recorded_before(cfg: MusicConfig) -> Callable[[Playback], bool]:
    """Whether the journal has this track, recorded since its current playback began."""

    def check(state: Playback) -> bool:
        began = datetime.now(UTC) - timedelta(seconds=state.position)
        return any(
            (p.player, p.artist, p.title) == (state.player, state.artist, state.title)
            for p in MPRIS.plays(cfg, since=began)
        )

    return check


class Sender(threading.Thread):
    """Talks to the scrobble targets, so that a slow server never delays the time keeping."""

    def __init__(self, cfg: MusicConfig, names: list[str], after_play: Callable[[], object]) -> None:
        super().__init__(daemon=True)
        self.cfg = cfg
        self.names = names
        self.after_play = after_play
        self.sends = bool(targets(cfg, names))
        self.unsent = {NAME}  # what an earlier run could not send
        self.current: Play | None = None
        self.jobs: queue.SimpleQueue[Play | str | None] = queue.SimpleQueue()

    def now_playing(self, play: Play) -> None:
        """Announce `play` (dropped if another one follows before it is sent)."""
        self.current = play
        self.jobs.put(play)

    def played(self, source: str) -> None:
        """Submit the new plays of history provider `source`."""
        self.jobs.put(source)

    def stop(self) -> None:
        """Finish the request in progress; unsent plays stay queued on disk."""
        self.jobs.put(None)
        self.join(timeout=10)

    def run(self) -> None:
        """Work through the jobs; failed submissions are repeated with growing delays."""
        delay, retry_at = RETRY_SECONDS, 0.0
        while True:
            wait = max(0.0, retry_at - time.monotonic()) if self.unsent else None
            try:
                job = self.jobs.get(timeout=wait)
            except queue.Empty:
                job = ""
            if job is None:
                return
            if isinstance(job, Play):
                if job is self.current and self.sends:
                    self._guard(partial(announce, self.cfg, self.names, job))
                continue
            if job:
                self.unsent.add(job)
                self._guard(self.after_play)
            self.unsent = {s for s in self.unsent if not self._submit(s)}
            delay = min(delay * 2, MAX_RETRY_SECONDS) if self.unsent else RETRY_SECONDS
            retry_at = time.monotonic() + delay

    def _submit(self, source: str) -> bool:
        if not self.sends:
            return True
        results = self._guard(partial(scrobble, self.cfg, self.names, source)) or []
        for r in results:
            if r.submitted:
                log.info("%s: %d submitted", r.target, r.submitted)
        return bool(results) and not any(r.error for r in results)

    def _guard[T](self, action: Callable[[], T]) -> T | None:
        try:
            return action()
        except MusicctlError as exc:
            log.warning("%s", exc)
        except Exception:  # the watcher must outlive any single failure
            log.exception("Unexpected error while scrobbling")
        return None


def watched_players(cfg: MusicConfig) -> list[str]:
    """`[watch] players`, by default those `musicctl play` knows (not browsers: they also play videos)."""
    names = cfg.section("watch").get("players", list(PLAYERS))
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError("Config key watch.players must be a list of player names")
    return names


def _terminate_when(stopped: threading.Event, proc: subprocess.Popen[bytes]) -> None:
    stopped.wait()
    proc.terminate()


def _monitor(wake: Callable[[], object], stopped: threading.Event) -> None:
    """Call `wake` for every signal of a player, for ever."""
    while not stopped.is_set():
        command = [*BUSCTL, *(f"--match={rule}" for rule in CHANGES), "monitor"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            assert proc.stdout is not None
            threading.Thread(target=_terminate_when, args=(stopped, proc), daemon=True).start()
            for _ in proc.stdout:
                wake()
        if not stopped.wait(2.0):
            log.warning("The player monitor ended; starting it again.")


def _has_own_history(player: str) -> bool:
    return player in HISTORY.names() and HISTORY.get(player).local


def watch(
    cfg: MusicConfig, names: list[str], after_play: Callable[[], object] = lambda: None, dry_run: bool = False
) -> int:
    """
    Record and submit plays until SIGTERM or Ctrl+C; returns how many were counted.

    A player that is also a history provider (cliamp) is never recorded twice: its own history
    is submitted instead, through the cursors `musicctl scrobble` uses.

    Raises:
        MusicctlError: Without busctl or a session bus.
        LibraryBusyError: If another watcher is running.
    """
    if shutil.which(BUSCTL[0]) is None:
        raise MusicctlError("watch needs busctl (part of systemd) to follow players.")
    players = watched_players(cfg)
    try:
        read_players(players, cfg.tracks_dir)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise MusicctlError(f"Cannot reach the session bus: {exc}") from exc
    if dry_run:
        return _watch(cfg, players, None)
    with library_lock(cfg.state_dir, timeout=0, filename=LOCK_FILENAME):
        sender = Sender(cfg, names, after_play)
        if not sender.sends:
            log.warning("No scrobble target configured: plays are only recorded.")
        sender.start()
        try:
            return _watch(cfg, players, sender)
        finally:
            sender.stop()


def _watch(cfg: MusicConfig, players: list[str], sender: Sender | None) -> int:
    changes: queue.SimpleQueue[None] = queue.SimpleQueue()  # its put() is safe in signal handlers
    stopped = threading.Event()
    tracker = Tracker(recorded_before(cfg))
    count = 0

    def stop() -> None:
        stopped.set()
        changes.put(None)

    with on_stop(stop):
        monitor = threading.Thread(target=_monitor, args=(lambda: changes.put(None), stopped), daemon=True)
        monitor.start()
        log.info("Watching %s", ", ".join(players))
        while not stopped.is_set():
            try:
                states = read_players(players, cfg.tracks_dir)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                if not stopped.is_set():
                    log.warning("Cannot read the players: %s", exc)
                states = {}
            for kind, play in tracker.update(states, time.monotonic()):
                count += kind == "play"
                _handle(cfg, kind, play, sender)
            try:
                changes.get(timeout=min(tracker.due(), RESYNC_SECONDS))
                stopped.wait(SETTLE_SECONDS)
                while not changes.empty():
                    changes.get_nowait()
            except queue.Empty:
                pass
        monitor.join(timeout=2)
    return count


def _handle(cfg: MusicConfig, kind: str, play: Play, sender: Sender | None) -> None:
    if kind == "now":
        log.debug("Now playing in %s: %s", play.player, play.label)
        if sender:
            sender.now_playing(play)
        return
    log.info("Played in %s: %s", play.player, play.label)
    if sender is None:
        return
    if _has_own_history(play.player):
        sender.played(play.player)
        return
    try:
        MPRIS.record(cfg, play)
    except OSError as exc:
        log.error("Could not record %s: %s", play.label, exc)
        return
    sender.played(NAME)

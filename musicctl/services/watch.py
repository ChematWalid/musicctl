"""
Live scrobbling: follows MPRIS players on the session bus and records what is really listened to.

`busctl monitor` reports that something changed; the state of every player is then read again
in full, so a missed or odd signal cannot leave wrong data behind. A play counts after half
the track or 4 minutes of listening; pauses and skipped parts are not listening.
"""

from __future__ import annotations

import logging
import math
import os
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from functools import partial

from ..core.config import MusicConfig
from ..core.lock import library_lock
from ..core.signals import on_stop
from ..errors import MusicctlError, UnreadableError
from ..history import HISTORY, Play
from ..history.cliamp import CLIAMP
from ..history.mpris import MPRIS, NAME
from ..history.scrobble import announce, scrobble, targets
from ..platform.media import bus_players, monitor
from . import last_played
from .control import MpvControl
from .listening import SETTLE_SECONDS, Playback, Tracker, read_players, recorded_before, watched_players
from .player import Started, started_players

log = logging.getLogger("musicctl")


LOCK_FILENAME = "watch.lock"
TAKE_OVER_SECONDS = 5.0
"""How often it is looked whether another watcher has ended."""
RESYNC_SECONDS = 30.0
RETRY_SECONDS = 60.0
MAX_RETRY_SECONDS = 1800.0


class Sender(threading.Thread):
    """Talks to the scrobble targets, so that a slow server never delays the time keeping."""

    def __init__(self, cfg: MusicConfig, names: list[str], after_play: Callable[[], object]) -> None:
        """What an earlier run could not send is tried first."""
        super().__init__(daemon=True)
        self.cfg = cfg
        self.names = names
        self.after_play = after_play
        self.sends = bool(targets(cfg, names))
        self.unsent = {NAME}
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
        """
        Work through the jobs; failed submissions are repeated with growing delays.

        cliamp soon forgets its plays, so they are copied also when nothing is sent.
        """
        delay, retry_at = RETRY_SECONDS, 0.0
        self._guard(partial(CLIAMP.keep, self.cfg))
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
                self._guard(partial(CLIAMP.keep, self.cfg))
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
        """The watcher must outlive any single failure."""
        try:
            return action()
        except MusicctlError as exc:
            log.warning("%s", exc)
        except Exception:
            log.exception("Unexpected error while scrobbling")
        return None


def _has_own_history(player: str) -> bool:
    return player in HISTORY.names() and HISTORY.get(player).local


def watch(
    cfg: MusicConfig,
    names: list[str],
    after_play: Callable[[], object] = lambda: None,
    dry_run: bool = False,
    wait: bool = False,
) -> int:
    """
    Record and submit plays until SIGTERM or Ctrl+C; returns how many were counted.

    A player that is also a history provider (cliamp) is never recorded twice: its own history
    is submitted instead, through the cursors `musicctl scrobble` uses.

    Args:
        wait: While another watcher is running, wait for its end: no play may be counted twice.

    Raises:
        MusicctlError: Without busctl or a session bus.
        LibraryBusyError: If another watcher is running, unless it waits.
    """
    players = watched_players(cfg)
    bus_players(players)
    if dry_run:
        return _watch(cfg, players, None)
    timeout, poll = (math.inf, TAKE_OVER_SECONDS) if wait else (0.0, 0.0)
    with library_lock(cfg.state_dir, timeout=timeout, poll=poll, filename=LOCK_FILENAME):
        sender = Sender(cfg, names, after_play)
        if not sender.sends:
            log.warning("No scrobble target configured: plays are only recorded.")
        sender.start()
        try:
            return _watch(cfg, players, sender)
        finally:
            sender.stop()


def _heard(cfg: MusicConfig, players: list[str]) -> dict[int, Playback]:
    """What plays, without previews: with mpv-mpris, one is on the bus like any other mpv."""
    states = read_players(players, cfg.tracks_dir)
    previews = [p for p in started_players(cfg, every_library=True) if p.preview]
    heard = {pid: s for pid, s in states.items() if not any(p.owns(pid) for p in previews)}
    for own in started_players(cfg) if "mpv" in players else []:
        if own.player != "mpv" or own.preview or any(own.owns(pid) for pid in heard):
            continue
        if playback := _own_mpv(cfg, own):
            heard[own.pid] = playback
    return heard


def _own_mpv(cfg: MusicConfig, started: Started) -> Playback | None:
    """What an mpv that musicctl started plays: without mpv-mpris it is not on the bus as itself."""
    try:
        now = MpvControl(cfg, started).status()
    except MusicctlError as exc:
        log.info("%s", exc)
        return None
    if now.state == "stopped" or not (now.artist and now.title):
        return None
    path = str(cfg.tracks_dir / now.file) if now.file else ""
    playing, position = now.state == "playing", now.position or 0.0
    return Playback("mpv", now.artist, now.title, path, "", int(now.duration or 0), playing, position)


class Ears:
    """
    What plays, each time it is asked for.

    When the players cannot be read once, as on a busy computer, they are taken to go on as before: a play must
    not end for that.
    """

    def __init__(self, cfg: MusicConfig, players: list[str]) -> None:
        self._cfg, self._players = cfg, players
        self._last: dict[int, Playback] = {}
        self._missed = False

    def now(self) -> dict[int, Playback]:
        """Nothing when they could not be read twice in a row."""
        try:
            self._last, self._missed = _heard(self._cfg, self._players), False
        except MusicctlError as exc:
            log.warning("Cannot read the players: %s", exc)
            self._last, self._missed = {} if self._missed else self._last, True
        return self._last


def _watch(cfg: MusicConfig, players: list[str], sender: Sender | None) -> int:
    """`SimpleQueue.put` is safe in signal handlers. What plays when it stops ends here for it."""
    changes: queue.SimpleQueue[None] = queue.SimpleQueue()
    stopped = threading.Event()
    tracker = Tracker(recorded_before(cfg))
    count = 0
    ears = Ears(cfg, players)

    def stop() -> None:
        stopped.set()
        changes.put(None)

    with on_stop(stop):
        signals = threading.Thread(target=monitor, args=(lambda: changes.put(None), stopped), daemon=True)
        signals.start()
        log.info("Watching %s", ", ".join(players))
        while not stopped.is_set():
            for kind, play in tracker.update(ears.now(), time.monotonic()):
                count += kind == "play"
                _handle(cfg, kind, play, sender)
            try:
                changes.get(timeout=min(tracker.due(), RESYNC_SECONDS))
                stopped.wait(SETTLE_SECONDS)
                while not changes.empty():
                    changes.get_nowait()
            except queue.Empty:
                pass
        for kind, play in tracker.update({}, time.monotonic()):
            count += kind == "play"
            _handle(cfg, kind, play, sender)
        signals.join(timeout=2)
    return count


def _source(cfg: MusicConfig, play: Play) -> str:
    """The list that `play` belongs to, if musicctl started the player."""
    if not any(own.player == play.player for own in started_players(cfg)):
        return ""
    source = last_played.source_of_song(cfg.state_dir, os.path.basename(play.path))
    return str(source) if source else ""


def _handle(cfg: MusicConfig, kind: str, play: Play, sender: Sender | None) -> None:
    if kind == "now":
        log.debug("Now playing in %s: %s", play.player, play.label)
        if sender:
            sender.now_playing(play)
        return
    if kind == "end":
        if sender and not _has_own_history(play.player):
            _keep(partial(MPRIS.note, cfg, play), play)
        return
    log.info("Played in %s: %s", play.player, play.label)
    if sender is None:
        return
    if _has_own_history(play.player):
        sender.played(play.player)
        return
    if _keep(partial(MPRIS.record, cfg, replace(play, source=_source(cfg, play))), play):
        sender.played(NAME)


def _keep(write: Callable[[], None], play: Play) -> bool:
    """Whether `write` worked. A full disk must not stop the watcher."""
    try:
        write()
    except (OSError, UnreadableError) as exc:
        log.error("Could not record %s: %s", play.label, exc)
        return False
    return True

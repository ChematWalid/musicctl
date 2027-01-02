"""What `tarab serve` tells its clients without being asked (`GET /events`)."""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import asdict
from typing import Any

from .core.activity import ActivityLog, Entry
from .core.config import MusicConfig
from .core.favourites import favourites_path
from .core.playlist_covers import covers_path
from .ops.bring_batch import with_states
from .services.control import follow
from .smart.warm import Stamp, stamp
from .themes.store import folder as themes_folder

log = logging.getLogger("tarab")

QUEUE_SIZE = 1000
POLL_SECONDS = 1.0
TRACKS_SECONDS = 5.0
"""A download or tag run changes `Tracks/` all the time, and to look at thousands of songs takes a while."""
RUNNING_SECONDS = 5.0
CLOSE_SECONDS = 2.0

type Event = dict[str, Any]
type Events = queue.Queue[Event | None]
type EventSource = Callable[[Callable[[], MusicConfig], threading.Event], Iterator[Event]]
"""
`source(config, stop)` returns an iterator of events and must end soon after `stop` is set. It is
called when the first client starts to listen, before that client gets its answer; the iterator runs
in a thread of its own until the last client is gone.
"""


def _about_playlists(cfg: MusicConfig) -> list[tuple[int, int] | None]:
    """The state of the files that say more than those of the playlists: the pins, the covers, the rules, and the themes."""
    found: list[tuple[int, int] | None] = []
    noted = favourites_path(cfg.state_dir), covers_path(cfg.state_dir)
    for path in (*noted, cfg.path, *sorted(themes_folder(cfg).glob("*.toml"))):
        try:
            st = path.stat() if path else None
        except FileNotFoundError:
            st = None
        found.append((st.st_mtime_ns, st.st_ino) if st else None)
    return found


def _changed(before: Stamp, now: Stamp) -> set[str]:
    """The names of the files that differ, without hidden ones."""
    names = {os.path.basename(path) for path, *_ in now ^ before}
    return {name for name in names if not name.startswith(".")}


def library_changes(config: Callable[[], MusicConfig], stop: threading.Event) -> Iterator[Event]:
    """`library` events for changes of playlists, their pins and rules, and tracks, whoever makes them."""
    cfg = config()
    first, first_songs, first_about = stamp(cfg.playlists_dir), stamp(cfg.tracks_dir), _about_playlists(cfg)

    def poll() -> Iterator[Event]:
        """After a change of the config, it may name other folders."""
        before, songs, about, looked = first, first_songs, first_about, time.monotonic()
        while not stop.wait(POLL_SECONDS):
            cfg = config()
            now, about_now, songs_now = stamp(cfg.playlists_dir), _about_playlists(cfg), songs
            if time.monotonic() - looked >= TRACKS_SECONDS:
                songs_now, looked = stamp(cfg.tracks_dir), time.monotonic()
            names = {n.removesuffix(".m3u8") for n in _changed(before, now) if n.endswith(".m3u8")}
            everything = about != about_now or bool(_changed(songs, songs_now))
            before, about, songs = now, about_now, songs_now
            if everything or names:
                yield {"type": "library", "playlists": None if everything else sorted(names)}

    return poll()


def player_changes(config: Callable[[], MusicConfig], stop: threading.Event) -> Iterator[Event]:
    """`player` events: the status now and after every change."""
    return ({"type": "player", **asdict(status)} for status in follow(config, stop))


def activity_changes(config: Callable[[], MusicConfig], stop: threading.Event) -> Iterator[Event]:
    """`activity` events for runs that start or end, of every process."""

    def read() -> tuple[object, list[Entry]]:
        journal = ActivityLog(config().state_dir)
        return journal.stamp(), journal.entries()

    seen, entries = read()
    before = {e.id: e.state for e in entries}

    def poll() -> Iterator[Event]:
        """
        A process that was killed leaves the log as it is, so it is looked at now and then while
        something runs.
        """
        nonlocal seen, before
        last = time.monotonic()
        while not stop.wait(POLL_SECONDS):
            due = "running" in before.values() and time.monotonic() - last >= RUNNING_SECONDS
            if ActivityLog(config().state_dir).stamp() == seen and not due:
                continue
            last = time.monotonic()
            seen, entries = read()
            for entry in reversed(entries):
                if before.get(entry.id) != entry.state:
                    yield {"type": "activity", "entry": asdict(with_states(config(), entry))}
            before = {e.id: e.state for e in entries}

    return poll()


EVENT_SOURCES: list[EventSource] = [library_changes, player_changes, activity_changes]


class EventHub:
    """Passes events to every listening client; a slow one loses events instead of blocking others."""

    def __init__(self, config: Callable[[], MusicConfig]) -> None:
        """`_stop` ends the sources."""
        self._config = config
        self._lock = threading.Lock()
        self._clients: list[Events] = []
        self._stop = threading.Event()
        self._closed = False

    def subscribe(self) -> Events:
        """A queue that receives every event from now on, and None when the server stops."""
        events: Events = queue.Queue(QUEUE_SIZE)
        with self._lock:
            if self._closed:
                events.put(None)
                return events
            if not self._clients:
                self._stop = threading.Event()
                for source in EVENT_SOURCES:
                    found = source(self._config, self._stop)
                    threading.Thread(target=self._forward, args=(found, self._stop), daemon=True).start()
            self._clients.append(events)
        return events

    def unsubscribe(self, events: Events) -> None:
        """Forget a client; the event sources end with the last one."""
        with self._lock:
            if events in self._clients:
                self._clients.remove(events)
            if not self._clients:
                self._stop.set()

    def publish(self, event: Event) -> None:
        """Queue `event` for every client."""
        with self._lock:
            for client in self._clients:
                self._put(client, event)

    def close(self) -> None:
        """End every stream, giving the clients a moment to read what is queued."""
        with self._lock:
            self._closed = True
            self._stop.set()
            for client in self._clients:
                self._put(client, None)
        deadline = time.monotonic() + CLOSE_SECONDS
        while self._clients and time.monotonic() < deadline:
            time.sleep(0.02)

    def _put(self, client: Events, event: Event | None) -> None:
        if client.full():
            with suppress(queue.Empty):
                while True:
                    client.get_nowait()
            client.put_nowait({"type": "missed"})
        client.put_nowait(event)

    def _forward(self, events: Iterator[Event], stop: threading.Event) -> None:
        """When one source fails, the other events keep coming."""
        try:
            for event in events:
                if stop.is_set():
                    return
                self.publish(event)
        except Exception:
            log.exception("An event source failed")

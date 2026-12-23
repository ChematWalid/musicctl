"""An mpv that musicctl started, over its JSON IPC socket: it has no MPRIS without a plugin."""

from __future__ import annotations

import json
import logging
import socket
import threading
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ...core.config import MusicConfig
from ...errors import MusicctlError
from ...formats.m3u import M3U
from ..last_played import source_of
from ..place import SHUFFLES
from ..player import PLAYLIST, STREAM, Started
from .state import Status, status_of

log = logging.getLogger("musicctl")


IPC_TIMEOUT = 2.0
NEW_PLAYER_SECONDS = 1.0  # nothing announces an mpv that musicctl has just started
MPV_COMMANDS: dict[str, tuple[Any, ...]] = {
    "pause": ("set_property", "pause", True),
    "resume": ("set_property", "pause", False),
    "toggle": ("cycle", "pause"),
    "next": ("playlist-next",),
    "previous": ("playlist-prev",),
}
PLACE = (
    *("playlist-pos", "playlist-count", "loop-playlist", "loop-file", "mute"),
    *("user-data/musicctl/shuffle", "user-data/musicctl/source", "user-data/musicctl-version"),
)
BATCH = 500  # more commands at once fill the socket with replies that nobody reads yet


def _loops(value: Any) -> bool:
    """Whether a loop option of mpv repeats. `1` is once, as without it."""
    return value not in (None, False, "no", 1)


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
        """The reply to each of at most `BATCH` commands."""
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
        now = status_of(
            self.cfg,
            self.name,
            "paused" if pause else "playing",
            (tags.get("artist", ""), tags.get("title") or str(title or ""), tags.get("album", "")),
            path,
            (position, duration),
            volume,
            bool(seekable),
        )
        index, tracks, loop, loop_file, mute, shuffle, source, version = place
        repeats = _loops(loop)
        now = replace(
            now,
            has_next=None if index is None or tracks is None else repeats or index + 1 < tracks,
            has_previous=None if index is None else repeats or index > 0,
            muted=bool(mute),
        )
        if self.started.preview:
            return self._preview(now, path)
        return replace(
            now,
            shuffle=shuffle or "off",  # its script has not begun yet
            shuffle_modes=SHUFFLES,
            repeat="one" if _loops(loop_file) else "all" if repeats else "off",
            queue_version=None if version is None else int(version),
            source=source_of(source),
        )

    def _preview(self, now: Status, path: str) -> Status:
        """`now` with the names that the list gives the song: a stream has none, or those of a video."""
        found = next((e for e in M3U.read(self.started.folder / PLAYLIST) if e.path_str == path), None)
        unnamed = Path(path).name
        if found and found.label != unnamed:
            artist, separator, title = found.label.partition(" - ")
            now = replace(now, artist=artist if separator else None, title=title or artist)
        elif now.title == unnamed:  # not loaded yet
            now = replace(now, title=None)
        return replace(now, url=path.removeprefix(STREAM), preview=True)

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

    def ask(self, *commands: tuple[Any, ...]) -> list[Any]:
        """What mpv returns for each command. Raises `MusicctlError` for the first one it refuses."""
        replies: list[dict[str, Any]] = []
        for i in range(0, len(commands), BATCH):
            replies += self._ask(*commands[i : i + BATCH])
        for command, reply in zip(commands, replies, strict=True):
            if reply.get("error") != "success":
                raise MusicctlError(f"mpv did not accept {command[0]}: {reply.get('error')}")
        return [reply.get("data") for reply in replies]

    def set_mode(self, mode: str, value: str) -> None:
        """Set `mode` to `value`; the order of the songs is up to `queue.py`."""
        if mode == "muted":
            self.ask(("set_property", "mute", value == "on"))
            return
        assert mode == "repeat"
        self.ask(
            ("set_property", "loop-playlist", "inf" if value == "all" else "no"),
            ("set_property", "loop-file", "inf" if value == "one" else "no"),
        )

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

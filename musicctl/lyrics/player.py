"""Following what a player is playing (track + position), for the live view."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Protocol

from ..errors import MusicctlError

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class Playback:
    """A player's state at a moment.

    Attributes:
        path: Local file playing ("" when unknown).
        title: Display title.
        playing: True while audio advances.
        position: Seconds into the track at `stamp`.
        duration: Track length in seconds.
        stamp: `time.monotonic()` when `position` was observed.
    """

    path: str = ""
    title: str = ""
    playing: bool = False
    position: float = 0.0
    duration: float = 0.0
    stamp: float = 0.0

    def now(self, speed: float = 1.0) -> float:
        """Position extrapolated to the present (frozen while paused)."""
        if not self.playing:
            return self.position
        return min(self.duration or float("inf"), self.position + (time.monotonic() - self.stamp) * speed)


class PlayerFollower(Protocol):
    """Source of `Playback` snapshots."""

    def start(self) -> None:
        """Begin following (may spawn a background thread)."""
        ...

    def snapshot(self) -> Playback:
        """Latest known state."""
        ...

    def stop(self) -> None:
        """Stop following."""
        ...


def _from_state(data: dict[str, object]) -> Playback:
    track = data.get("track") or {}
    assert isinstance(track, dict)
    return Playback(
        path=str(track.get("path") or ""),
        title=str(track.get("title") or ""),
        playing=data.get("state") == "playing",
        position=float(data.get("position") or 0.0),  # type: ignore[arg-type]
        duration=float(data.get("duration") or track.get("duration_secs") or 0.0),  # type: ignore[arg-type]
        stamp=time.monotonic(),
    )


class CliampFollower:
    """
    Follows cliamp through `cliamp remote events runtime.state` (NDJSON pushed on every
    change: track, seek, pause), re-synced with `cliamp status --json` every few seconds.
    """

    RESYNC_SECONDS = 5.0

    def __init__(self) -> None:
        self._state = Playback()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._stop = threading.Event()

    def _set(self, playback: Playback) -> None:
        with self._lock:
            self._state = playback

    def _poll(self) -> None:
        proc = subprocess.run(
            ["cliamp", "status", "--json"], capture_output=True, encoding="utf-8", check=False, timeout=5
        )
        if proc.returncode == 0 and proc.stdout.strip():
            self._set(_from_state(json.loads(proc.stdout)))

    def _events(self) -> None:
        while not self._stop.is_set():
            self._proc = subprocess.Popen(
                ["cliamp", "remote", "events", "runtime.state"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                encoding="utf-8",
            )
            assert self._proc.stdout is not None
            for line in self._proc.stdout:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("event") == "runtime.state":
                    self._set(_from_state(event.get("data", {})))
            if not self._stop.wait(2.0):
                log.debug("cliamp event stream ended; reconnecting")

    def _resync(self) -> None:
        while not self._stop.wait(self.RESYNC_SECONDS):
            try:
                self._poll()
            except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
                log.debug("cliamp status failed: %s", exc)

    def start(self) -> None:
        """Start the event and re-sync threads."""
        if shutil.which("cliamp") is None:
            raise MusicctlError("cliamp is not installed; `lyrics live` follows what it plays.")
        try:
            self._poll()
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            log.debug("Initial cliamp status failed: %s", exc)
        threading.Thread(target=self._events, daemon=True).start()
        threading.Thread(target=self._resync, daemon=True).start()

    def snapshot(self) -> Playback:
        """Latest state."""
        with self._lock:
            return self._state

    def stop(self) -> None:
        """Stop threads and the event subprocess."""
        self._stop.set()
        if self._proc is not None:
            self._proc.terminate()

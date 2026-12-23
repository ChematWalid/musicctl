"""MPRIS players on the session bus, through `busctl`."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from ..errors import MusicctlError

log = logging.getLogger("musicctl")

BUS_PREFIX = "org.mpris.MediaPlayer2."
OBJECT = "/org/mpris/MediaPlayer2"
OWN_NAME = f"{BUS_PREFIX}musicctl"  # of mpris_server.py
INTERFACE = "org.mpris.MediaPlayer2.Player"
BUSCTL = ("busctl", "--user", "--json=short")
CHANGES = (
    f"type='signal',path='{OBJECT}'",
    "type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',"
    "arg0namespace='org.mpris.MediaPlayer2'",
)
CALL_TIMEOUT = 5
# What a call may raise; usually the player has just quit.
BUS_ERRORS = (OSError, ValueError, TypeError, AttributeError, LookupError, subprocess.SubprocessError)


@dataclass(frozen=True)
class BusPlayer:
    """One bus name of a player.

    Attributes:
        name: Short name (`mpv`, `vlc`...).
        pid: Its process; one VLC owns several names, even on several connections.
    """

    name: str
    pid: int
    connection: str

    def properties(self) -> dict[str, Any]:
        """All player properties, as `{"Name": {"type", "data"}}`. Raises one of `BUS_ERRORS`."""
        reply = self._call("org.freedesktop.DBus.Properties", "GetAll", "s", INTERFACE)
        properties: dict[str, Any] = reply["data"][0]
        return properties

    def call(self, method: str, *signature_and_args: str) -> None:
        """Call a player method. Raises one of `BUS_ERRORS`."""
        self._call(INTERFACE, method, *signature_and_args)

    def set_volume(self, volume: float) -> None:
        """Set the volume (1.0 is 100 %). Raises one of `BUS_ERRORS`."""
        self.set_property("Volume", "d", str(volume))

    def set_property(self, name: str, signature: str, value: str) -> None:
        """Set a player property. Raises one of `BUS_ERRORS`."""
        self._call("org.freedesktop.DBus.Properties", "Set", "ssv", INTERFACE, name, signature, value)

    def _call(self, interface: str, *args: str) -> Any:
        return busctl("--auto-start=no", "call", "--", self.connection, OBJECT, interface, *args)


def session_bus() -> str:
    """Address of the session bus ("" without one)."""
    if address := os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return address
    usual = Path(os.environ.get("XDG_RUNTIME_DIR", "/nonexistent"), "bus")
    return f"unix:path={usual}" if usual.is_socket() else ""


def busctl(*args: str) -> Any:
    """What `busctl` answers to these arguments. Raises one of `BUS_ERRORS`."""
    try:
        proc = subprocess.run(
            [*BUSCTL, *args], capture_output=True, text=True, check=False, timeout=CALL_TIMEOUT
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"no reply within {CALL_TIMEOUT} s") from exc
    if proc.returncode != 0:
        raise OSError(proc.stderr.strip() or f"busctl exited with {proc.returncode}")
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def bus_players(names: list[str]) -> list[BusPlayer]:
    """
    Every bus name of the running players in `names`.

    `OWN_NAME` is left out: it stands for an mpv that is reached, and listed, without the bus.

    Raises:
        MusicctlError: Without busctl or a session bus.
    """
    if shutil.which(BUSCTL[0]) is None:
        raise MusicctlError("Following and controlling players needs busctl (part of systemd).")
    try:
        rows = busctl("--acquired", "list")
        found = [
            BusPlayer(row["name"].removeprefix(BUS_PREFIX).split(".")[0], row["pid"], row["connection"])
            for row in rows
            if row["name"].startswith(BUS_PREFIX) and row["name"] != OWN_NAME
        ]
    except BUS_ERRORS as exc:
        raise MusicctlError(f"Cannot reach the session bus: {exc}") from exc
    return [p for p in found if p.name in names]


@dataclass(frozen=True)
class BusTrack:
    """The track in a player's properties; unknown values are empty or 0."""

    artist: str
    title: str
    album: str
    path: str
    track_id: str
    microseconds: int


def read_track(props: dict[str, Any]) -> BusTrack:
    """The track MPRIS player properties describe."""
    meta = {k: v.get("data") for k, v in props.get("Metadata", {}).get("data", {}).items()}
    artist = meta.get("xesam:artist") or ""
    if isinstance(artist, list):
        artist = ", ".join(a for a in artist if a)
    address = str(meta.get("xesam:url") or "")
    url = urlsplit(address)
    path = unquote(url.path) if url.scheme == "file" else ""
    if address.startswith("/"):  # cliamp sends a plain path
        path = address
    return BusTrack(
        str(artist),
        str(meta.get("xesam:title") or ""),
        str(meta.get("xesam:album") or ""),
        path,
        str(meta.get("mpris:trackid") or ""),
        int(meta.get("mpris:length") or 0),
    )


def names_of(artist: str, title: str, path: str, tracks_dir: Path) -> tuple[str, str]:
    """Artist and title; when a tag is missing, both from the name of a file in `Tracks/`."""
    if not (artist and title) and path and (tracks_dir / Path(path).name).is_file():
        artist, _, title = Path(path).stem.partition(" - ")
    return artist, title


def _terminate_when(stopped: threading.Event, proc: subprocess.Popen[bytes]) -> None:
    stopped.wait()
    proc.terminate()


def monitor(wake: Callable[[], object], stopped: threading.Event) -> None:
    """Call `wake` for every signal of a player, until `stopped`."""
    while not stopped.is_set():
        command = [*BUSCTL, *(f"--match={rule}" for rule in CHANGES), "monitor"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            assert proc.stdout is not None
            threading.Thread(target=_terminate_when, args=(stopped, proc), daemon=True).start()
            for _ in proc.stdout:
                wake()
        if not stopped.wait(2.0):
            log.warning("The player monitor ended; starting it again.")

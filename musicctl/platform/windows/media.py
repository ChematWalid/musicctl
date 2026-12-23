"""Players of any origin, from the media controls of Windows. Issue #40 fills this in."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ...errors import MusicctlError

BUS_PREFIX = "org.mpris.MediaPlayer2."
OBJECT = "/org/mpris/MediaPlayer2"
OWN_NAME = f"{BUS_PREFIX}musicctl"
INTERFACE = "org.mpris.MediaPlayer2.Player"
BUS_ERRORS = (OSError, ValueError, TypeError, AttributeError, LookupError)
MISSING = "Following and controlling other players does not work on Windows yet."


@dataclass(frozen=True)
class BusPlayer:
    """One player.

    Attributes:
        name: Short name (`mpv`, `vlc`...).
    """

    name: str
    pid: int
    connection: str

    def properties(self) -> dict[str, Any]:
        """What it plays, named and valued as in MPRIS: `{"Name": {"data"}}`. Raises one of `BUS_ERRORS`."""
        raise MusicctlError(MISSING)

    def call(self, method: str, *signature_and_args: str) -> None:
        """Call a method of MPRIS. Raises one of `BUS_ERRORS`."""
        raise MusicctlError(MISSING)

    def set_volume(self, volume: float) -> None:
        """Set the volume (1.0 is 100 %). Raises one of `BUS_ERRORS`."""
        raise MusicctlError(MISSING)

    def set_property(self, name: str, signature: str, value: str) -> None:
        """Set a property of MPRIS. Raises one of `BUS_ERRORS`."""
        raise MusicctlError(MISSING)


def session_bus() -> str:
    """Address of the session bus: there is none."""
    return ""


def bus_players(names: list[str]) -> list[BusPlayer]:
    """The running players in `names`. Raises `MusicctlError` when they cannot be asked."""
    raise MusicctlError(MISSING)


def monitor(wake: Callable[[], object], stopped: threading.Event) -> None:
    """Call `wake` for every change of a player, until `stopped`."""
    raise MusicctlError(MISSING)

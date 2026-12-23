"""Named pipes. Issue #40 fills this in."""

from __future__ import annotations

import socket
from pathlib import Path

from ...errors import MusicctlError

MAX_ADDRESS = 256
"""The longest name of a pipe."""


def connect(address: Path, timeout: float | None = None) -> socket.socket:
    """A connection to the program that waits at `address`. Raises `OSError` when none does."""
    raise MusicctlError("Controlling mpv does not work on Windows yet.")

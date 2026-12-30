"""Unix sockets."""

from __future__ import annotations

import os
import socket
from pathlib import Path

from ..connection import Connection

MAX_ADDRESS = 107
"""The longest path of a socket on Linux, in bytes."""


def address(folder: Path) -> Path:
    """Where the program whose files are in `folder` waits."""
    return folder / "mpv.sock"


def problem(address: Path) -> str:
    """Why no program can wait at `address`; empty when one can."""
    if len(os.fsencode(address)) <= MAX_ADDRESS:
        return ""
    return f"The path of mpv's control socket is too long ({address}): set XDG_RUNTIME_DIR."


def waits(address: Path) -> bool:
    """Whether a program waits at `address`."""
    return address.exists()


def connect(address: Path, timeout: float | None = None) -> Connection:
    """A connection to the program that waits at `address`. Raises `OSError` when none does."""
    connection = socket.socket(socket.AF_UNIX)
    try:
        connection.settimeout(timeout)
        connection.connect(str(address))
    except BaseException:
        connection.close()
        raise
    return connection

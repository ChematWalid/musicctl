"""Unix sockets."""

from __future__ import annotations

import socket
from pathlib import Path

MAX_ADDRESS = 107
"""The longest path of a socket on Linux, in bytes."""


def connect(address: Path, timeout: float | None = None) -> socket.socket:
    """A connection to the program that waits at `address`. Raises `OSError` when none does."""
    connection = socket.socket(socket.AF_UNIX)
    try:
        connection.settimeout(timeout)
        connection.connect(str(address))
    except BaseException:
        connection.close()
        raise
    return connection

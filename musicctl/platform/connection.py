"""What `ipc.connect` returns on every system: the part of a socket that is needed."""

from __future__ import annotations

from typing import Protocol


class Connection(Protocol):
    """An open connection for one thread. What it waits for raises `TimeoutError`, any other end `OSError`."""

    def settimeout(self, seconds: float | None, /) -> None:
        """How long `sendall` and `recv` wait; None for ever."""

    def sendall(self, data: bytes, /) -> None:
        """Send all of `data`."""

    def recv(self, size: int, /) -> bytes:
        """The next at most `size` bytes, as soon as there are any; empty at the end."""

    def close(self) -> None:
        """End it."""

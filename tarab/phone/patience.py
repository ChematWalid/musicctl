"""Reading from a phone that may be slow, may never stop, or may not be a phone."""

from __future__ import annotations

import io
import socket
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from _typeshed import WriteableBuffer

IDLE_SECONDS = 30.0
"""How long an open connection may wait for the next request."""
REQUEST_SECONDS = 10.0
"""How long a request may take from its first byte to its last."""
MAX_REQUEST_BYTES = 16 * 1024


class RequestTooLongError(ConnectionError):
    """More than `MAX_REQUEST_BYTES`: the connection ends."""


class PatientReader(io.RawIOBase):
    """
    What comes from a socket, until a request takes too long or is too long.

    A timeout of the socket alone is not enough: it begins again with each byte.
    """

    def __init__(self, connection: socket.socket) -> None:
        self._connection = connection
        self.begin()

    def begin(self) -> None:
        """Another request may come now."""
        self._began = False
        self._read = 0
        self._deadline = time.monotonic() + IDLE_SECONDS

    def readable(self) -> bool:
        """It is only for reading."""
        return True

    def readinto(self, buffer: WriteableBuffer) -> int:
        """Raises `TimeoutError` or `RequestTooLongError` when it is enough."""
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        self._connection.settimeout(left)
        count = self._connection.recv_into(buffer)
        if not self._began:
            self._began = True
            self._deadline = time.monotonic() + REQUEST_SECONDS
        self._read += count
        if self._read > MAX_REQUEST_BYTES:
            raise RequestTooLongError
        return count

"""Named pipes."""

from __future__ import annotations

import _winapi
import sys
import time
from contextlib import suppress
from pathlib import Path

from ..connection import Connection

assert sys.platform == "win32"

BUSY_SECONDS = 2.0
BUFFER = 65536
NOT_THERE, BUSY = 2, 231


def address(folder: Path) -> Path:
    """Where the program whose files are in `folder` waits."""
    return Path(rf"\\.\pipe\musicctl-{folder.name}")


def problem(address: Path) -> str:
    """Why no program can wait at `address`; empty when one can."""
    return ""


def waits(address: Path) -> bool:
    """Whether a program waits at `address`. Any other error means that it is busy."""
    try:
        _winapi.WaitNamedPipe(str(address), 1)
    except OSError as exc:
        return exc.winerror != NOT_THERE
    return True


def connect(address: Path, timeout: float | None = None) -> Connection:
    """
    A connection to the program that waits at `address`. Raises `OSError` when none does.

    The program opens the next pipe as soon as somebody has taken the last.
    """
    access = _winapi.GENERIC_READ | _winapi.GENERIC_WRITE
    deadline = time.monotonic() + (BUSY_SECONDS if timeout is None else timeout)
    while True:
        try:
            handle = _winapi.CreateFile(
                *(str(address), access, 0, _winapi.NULL, _winapi.OPEN_EXISTING),
                *(_winapi.FILE_FLAG_OVERLAPPED, _winapi.NULL),
            )
            return Pipe(handle, timeout)
        except OSError as exc:
            if exc.winerror != BUSY or time.monotonic() > deadline:
                raise
        with suppress(OSError):
            _winapi.WaitNamedPipe(str(address), 100)


class Pipe:
    """
    A `Connection`. It always reads, also while it sends.

    The other side may stop reading until somebody takes its answers: then both would wait for ever.
    """

    def __init__(self, handle: int, timeout: float | None) -> None:
        self._handle = handle
        self._timeout = timeout
        self._reading: _winapi.Overlapped | None = None
        self._received = b""
        self._ended = False

    def settimeout(self, seconds: float | None, /) -> None:
        """How long `sendall` and `recv` wait; None for ever."""
        self._timeout = seconds

    def sendall(self, data: bytes, /) -> None:
        """Send all of `data`."""
        writing, _ = _winapi.WriteFile(self._handle, data, overlapped=True)
        try:
            while not self._wait(writing):
                self._take()
        except BaseException:
            _give_up(writing)
            raise
        writing.GetOverlappedResult(True)

    def recv(self, size: int, /) -> bytes:
        """The next at most `size` bytes, as soon as there are any; empty at the end."""
        while not self._received:
            self._read()
            if self._ended:
                return b""
            self._wait()
            self._take()
        found, self._received = self._received[:size], self._received[size:]
        return found

    def close(self) -> None:
        """End it."""
        if self._reading:
            _give_up(self._reading)
        _winapi.CloseHandle(self._handle)

    def _read(self) -> None:
        """Begin to read, if it does not already."""
        if self._reading or self._ended:
            return
        try:
            self._reading, _ = _winapi.ReadFile(self._handle, BUFFER, overlapped=True)
        except BrokenPipeError:
            self._ended = True

    def _take(self) -> None:
        """Keep what was read."""
        reading, self._reading = self._reading, None
        assert reading
        try:
            reading.GetOverlappedResult(True)
            self._received += reading.getbuffer() or b""
        except BrokenPipeError:
            self._ended = True

    def _wait(self, writing: _winapi.Overlapped | None = None) -> bool:
        """Until something is written (True) or read. Raises `TimeoutError`."""
        self._read()
        events = [operation.event for operation in (writing, self._reading) if operation]
        limit = _winapi.INFINITE if self._timeout is None else round(self._timeout * 1000)
        first = _winapi.WaitForMultipleObjects(events, False, limit)
        if first == _winapi.WAIT_TIMEOUT:
            raise TimeoutError("timed out")
        return writing is not None and first == _winapi.WAIT_OBJECT_0


def _give_up(operation: _winapi.Overlapped) -> None:
    """Cancel, and wait until Windows no longer uses its memory."""
    operation.cancel()
    with suppress(OSError):
        operation.GetOverlappedResult(True)

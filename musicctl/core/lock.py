"""Exclusive library lock shared with spotify-sync (`<state_dir>/sync.lock`)."""

from __future__ import annotations

import fcntl
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..errors import EXIT_BUSY, MusicctlError

LOCK_FILENAME = "sync.lock"


class LibraryBusyError(MusicctlError):
    """Raised when another musicctl/spotify-sync process holds the library lock."""

    exit_code = EXIT_BUSY


@contextmanager
def library_lock(
    state_dir: Path, timeout: float = 10.0, poll: float = 0.25, filename: str = LOCK_FILENAME
) -> Iterator[Path]:
    """
    Hold an exclusive `flock` on `<state_dir>/sync.lock` for the duration of the block.

    Waits up to `timeout` seconds for a running sync to finish, then raises
    `LibraryBusyError`. Uses the same lock file as `spotify-sync`, so playlist edits
    never interleave with a daily sync.

    Args:
        state_dir: Directory holding the lock file (created if missing).
        timeout: Seconds to wait for the lock before giving up.
        poll: Seconds between acquisition attempts.
        filename: Another lock file, for work that must not overlap but leaves the library alone.

    Yields:
        Path of the lock file.
    """
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_path = state_dir / filename
    deadline = time.monotonic() + timeout
    with lock_path.open("a+") as handle:
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() >= deadline:
                    what, why = (
                        ("Library", "a spotify-sync run is probably in progress. Try again later.")
                        if filename == LOCK_FILENAME
                        else (filename.removesuffix(".lock"), "it is already running.")
                    )
                    raise LibraryBusyError(
                        f"{what} is locked by another process ({lock_path}); {why}"
                    ) from exc
                time.sleep(poll)
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        try:
            yield lock_path
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

"""Exclusive library lock shared with spotify-sync (`<state_dir>/sync.lock`)."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

from ..errors import EXIT_BUSY, MusicctlError
from ..platform.locks import holder, release, take
from .jobs import check_cancelled, current_job

log = logging.getLogger("musicctl")

LOCK_FILENAME = "sync.lock"
DOWNLOADS_FILENAME = "downloads.lock"
BRIEF_SECONDS = 2.0
type Changing = Callable[[], AbstractContextManager[object]]
"""Gives what is held while the library is changed: only for the writing, not while something is looked for."""
BUSY = {
    LOCK_FILENAME: "The library is locked: something else is changing it ({}). Try again in a moment.",
    DOWNLOADS_FILENAME: "Other songs are being downloaded ({}). Try again when that is done.",
}
WAITING = {
    LOCK_FILENAME: "Waiting for another job to finish with the library...",
    DOWNLOADS_FILENAME: "Waiting for the downloads...",
}

_held: set[Path] = set()
"""Lock files that this process holds."""


class LibraryBusyError(MusicctlError):
    """Raised when another musicctl/spotify-sync process holds the library lock."""

    exit_code = EXIT_BUSY


def lock_holder(state_dir: Path, filename: str) -> int | None:
    """The process that holds a lock of `library_lock`; None when nobody does."""
    return holder(state_dir / filename)


@contextmanager
def library_lock(
    state_dir: Path, timeout: float = 10.0, poll: float = 0.25, filename: str = LOCK_FILENAME
) -> Iterator[Path]:
    """
    Hold an exclusive lock on `<state_dir>/sync.lock` for the duration of the block.

    Waits up to `timeout` seconds for another change to finish, then raises
    `LibraryBusyError`. Uses the same lock file as `spotify-sync`, so playlist edits
    never interleave with a daily sync. A job of `musicctl serve` does not count the time
    another job of the same server holds the lock.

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
    announced = False
    with lock_path.open("a+", encoding="utf-8") as handle:
        while True:
            check_cancelled()
            try:
                take(handle)
                break
            except BlockingIOError as exc:
                job = current_job()
                waits = job is not None and job.waits and lock_path in _held
                if waits:
                    deadline = time.monotonic() + timeout
                if not announced and (waits or (filename == DOWNLOADS_FILENAME and timeout > 0)):
                    log.info(WAITING.get(filename, WAITING[LOCK_FILENAME]))
                    announced = True
                if not waits and time.monotonic() >= deadline:
                    other = f"{filename.removesuffix('.lock')} is already running ({{}})."
                    raise LibraryBusyError(BUSY.get(filename, other).format(lock_path)) from exc
                time.sleep(poll)
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        _held.add(lock_path)
        try:
            if (job := current_job()) is not None:
                job.begin_change()
            yield lock_path
        finally:
            _held.discard(lock_path)
            release(handle)


@contextmanager
def brief_lock(path: Path) -> Iterator[None]:
    """
    Hold `path` while one file of musicctl is read and written, which takes milliseconds.

    Unlike `library_lock` it also works for a job that was cancelled.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        deadline = time.monotonic() + BRIEF_SECONDS
        while True:
            try:
                take(handle)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"{handle.name} stays locked") from None
                time.sleep(0.01)
        try:
            yield
        finally:
            release(handle)

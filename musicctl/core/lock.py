"""Exclusive library lock shared with spotify-sync (`<state_dir>/sync.lock`)."""

from __future__ import annotations

import fcntl
import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..errors import EXIT_BUSY, MusicctlError
from .jobs import check_cancelled, current_job

log = logging.getLogger("musicctl")

LOCK_FILENAME = "sync.lock"
BRIEF_SECONDS = 2.0

_held: set[Path] = set()  # lock files this process holds


class LibraryBusyError(MusicctlError):
    """Raised when another musicctl/spotify-sync process holds the library lock."""

    exit_code = EXIT_BUSY


def lock_holder(state_dir: Path, filename: str) -> int | None:
    """
    The process that holds a lock of `library_lock` on Linux; None when nobody does.

    It only looks: to try the lock would take it for a moment from one that is just starting.
    """
    path = state_dir / filename
    try:
        written, inode = path.read_text(encoding="utf-8").strip(), str(path.stat().st_ino)
        locks = Path("/proc/locks").read_text(encoding="utf-8")
    except OSError:
        return None
    # 1: FLOCK  ADVISORY  WRITE 1234 08:02:5678 0 EOF
    held = {
        (line[4], line[5].rpartition(":")[2])
        for line in map(str.split, locks.splitlines())
        if "FLOCK" in line
    }
    return int(written) if (written, inode) in held else None


@contextmanager
def library_lock(
    state_dir: Path, timeout: float = 10.0, poll: float = 0.25, filename: str = LOCK_FILENAME
) -> Iterator[Path]:
    """
    Hold an exclusive `flock` on `<state_dir>/sync.lock` for the duration of the block.

    Waits up to `timeout` seconds for a running sync to finish, then raises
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
    with lock_path.open("a+") as handle:
        while True:
            check_cancelled()
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                job = current_job()
                if job is not None and job.waits and lock_path in _held:
                    deadline = time.monotonic() + timeout
                    if not announced:
                        log.info("Waiting for another job to finish with the library...")
                    announced = True
                elif time.monotonic() >= deadline:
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
        _held.add(lock_path)
        try:
            yield lock_path
        finally:
            _held.discard(lock_path)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def brief_lock(path: Path) -> Iterator[None]:
    """
    Hold `path` while one file of musicctl is read and written, which takes milliseconds.

    Unlike `library_lock` it also works for a job that was cancelled.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        deadline = time.monotonic() + BRIEF_SECONDS
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"{handle.name} stays locked") from None
                time.sleep(0.01)
        yield

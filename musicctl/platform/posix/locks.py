"""Locks of `flock`. They vanish with the last process that has the open file."""

from __future__ import annotations

import fcntl
from pathlib import Path
from typing import IO, Any


def take(file: IO[Any], shared: bool = False) -> None:
    """Lock the open `file`, with `shared` beside others who do the same. Raises `BlockingIOError` when it is taken."""
    fcntl.flock(file, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)


def release(file: IO[Any]) -> None:
    """Give up the lock that `take` got with the same `file`."""
    fcntl.flock(file, fcntl.LOCK_UN)


def holder(path: Path) -> int | None:
    """
    The process that has `path` locked and wrote its number into it; None when nobody does.

    It only looks: to try the lock would take it for a moment from one that is just starting. A line is
    `1: FLOCK  ADVISORY  WRITE 1234 08:02:5678 0 EOF`.
    """
    try:
        written, inode = path.read_text(encoding="utf-8").strip(), str(path.stat().st_ino)
        locks = Path("/proc/locks").read_text(encoding="utf-8")
    except OSError:
        return None
    held = {
        (line[4], line[5].rpartition(":")[2])
        for line in map(str.split, locks.splitlines())
        if "FLOCK" in line
    }
    return int(written) if (written, inode) in held else None

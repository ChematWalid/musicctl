"""Locks on one byte far behind the text of a file, so that others can still read what is in it."""

from __future__ import annotations

import msvcrt
import os
import sys
import time
from pathlib import Path
from typing import IO, Any

assert sys.platform == "win32"

PLACE = 1 << 30
LOOKS = 3
LOOK_SECONDS = 0.01


def _at_place(file: IO[Any], mode: int) -> None:
    descriptor = file.fileno()
    before = os.lseek(descriptor, 0, os.SEEK_CUR)
    os.lseek(descriptor, PLACE, os.SEEK_SET)
    try:
        msvcrt.locking(descriptor, mode, 1)
    finally:
        os.lseek(descriptor, before, os.SEEK_SET)


def take(file: IO[Any], shared: bool = False) -> None:
    """
    Lock the open `file`; `shared` makes no difference here. Raises `BlockingIOError` when it is taken.

    It looks more than once, since `holder` has the lock for a moment.
    """
    for look in range(LOOKS):
        try:
            return _at_place(file, msvcrt.LK_NBLCK)
        except PermissionError as exc:
            if look == LOOKS - 1:
                raise BlockingIOError(exc.errno, f"{file.name} is locked") from exc
        time.sleep(LOOK_SECONDS)


def release(file: IO[Any]) -> None:
    """Give up the lock that `take` got with the same `file`."""
    _at_place(file, msvcrt.LK_UNLCK)


def holder(path: Path) -> int | None:
    """The process that has `path` locked and wrote its number into it; None when nobody does."""
    try:
        with path.open(encoding="utf-8") as file:
            try:
                _at_place(file, msvcrt.LK_NBLCK)
            except PermissionError:
                return int(file.read().strip())
            release(file)
    except (OSError, ValueError):
        pass
    return None

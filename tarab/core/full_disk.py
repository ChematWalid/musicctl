"""A full disk is told as one, whoever came upon it."""

from __future__ import annotations

import errno
from collections.abc import Iterator
from contextlib import contextmanager

from ..errors import FullDiskError, MusicctlError

FULL = (errno.ENOSPC, errno.EDQUOT)


def _is_full(exc: BaseException | None) -> bool:
    return isinstance(exc, OSError) and exc.errno in FULL


@contextmanager
def full_disk_told() -> Iterator[None]:
    """
    An `OSError` of a full disk becomes a `FullDiskError`, and an error that it caused leads to the same.

    Raises:
        FullDiskError: For the first.
    """
    try:
        yield
    except MusicctlError as exc:
        if _is_full(exc.__cause__) and not exc.action:
            exc.action = "full_disk"
        raise
    except OSError as exc:
        if _is_full(exc):
            raise FullDiskError(exc.filename) from exc
        raise

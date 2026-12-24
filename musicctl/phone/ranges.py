"""Which part of a file an app wants: with `Range` it jumps in a song, and goes on where it was cut off."""

from __future__ import annotations

import re

RANGE = re.compile(r"bytes=([0-9]{0,18})-([0-9]{0,18})")
"""One part. Several at once are not needed for music; whoever asks for them gets the whole file, as HTTP allows."""


class NoSuchPartError(Exception):
    """The file ends before the part that was asked for begins."""


def part_of(header: str, size: int) -> tuple[int, int] | None:
    """
    Where the part of a file of `size` bytes begins, and where the next one would. None: the whole file.

    `bytes=100-` is all from there on, `bytes=-100` the last ones.

    Raises:
        NoSuchPartError: If there is nothing there.
    """
    found = RANGE.fullmatch(header.strip())
    if found is None or not any(found.groups()):
        return None
    first, last = found.groups()
    if not first:
        start, stop = max(0, size - int(last)), size
    else:
        start, stop = int(first), min(size, int(last) + 1) if last else size
        if last and int(last) < start:
            return None
    if start >= size:
        raise NoSuchPartError
    return start, stop

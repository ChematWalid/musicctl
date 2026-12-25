"""The encoding of what is read and printed, which without this is that of the country."""

from __future__ import annotations

import errno
import io
import os
import sys

CLOSED = (errno.EPIPE, errno.EINVAL)
"""What a pipe without a reader answers; Python has no name of its own for the usual one, so it is "invalid"."""


def use_utf8() -> None:
    """
    For this program and those that it starts. Python writes files in it too then, if they are Python.

    Without a console there are no such streams.
    """
    os.environ["PYTHONUTF8"] = "1"
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")


def reader_left(exc: OSError) -> bool:
    """
    Whether `exc` came since nobody reads the output any more, as after `| select -first 1`.

    Then Python does not tell of it at its end. Windows has no question for that, so one more line is tried.
    """
    if exc.errno not in CLOSED or sys.stdout is None:
        return False
    try:
        output = sys.stdout.fileno()
    except (OSError, ValueError):
        return False
    try:
        os.write(output, b"\n")
    except OSError as again:
        if again.errno not in CLOSED:
            return False
        os.dup2(os.open(os.devnull, os.O_WRONLY), output)
        return True
    return False

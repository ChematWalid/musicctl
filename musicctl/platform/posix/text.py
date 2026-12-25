"""The encoding of what is read and printed."""

from __future__ import annotations

import os
import select
import sys


def use_utf8() -> None:
    """Nothing to do: it is UTF-8 here."""


def reader_left() -> bool:
    """Whether nobody reads the output any more, as after `| head`. Then Python does not tell of it at its end."""
    try:
        output = sys.stdout.fileno()
    except (OSError, ValueError):
        return False
    asked = select.poll()
    asked.register(output, select.POLLOUT)
    if not any(state & select.POLLERR for _output, state in asked.poll(0)):
        return False
    os.dup2(os.open(os.devnull, os.O_WRONLY), output)
    return True

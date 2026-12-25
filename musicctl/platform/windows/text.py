"""The encoding of what is read and printed, which without this is that of the country."""

from __future__ import annotations

import io
import os
import sys


def use_utf8() -> None:
    """
    For this program and those that it starts. Python writes files in it too then, if they are Python.

    Without a console there are no such streams.
    """
    os.environ["PYTHONUTF8"] = "1"
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")


def reader_left() -> bool:
    """Not known here: Windows tells of it with an ordinary error."""
    return False

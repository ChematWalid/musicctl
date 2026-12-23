"""How programs are called."""

from __future__ import annotations

import subprocess

EDITOR = "notepad"
"""When the user has not chosen one."""


def command_line(words: list[str]) -> str:
    """`words` as one line for the shell."""
    return subprocess.list2cmdline(words)

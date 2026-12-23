"""How programs are called."""

from __future__ import annotations

import shlex

EDITOR = "nano"
"""When the user has not chosen one."""


def command_line(words: list[str]) -> str:
    """`words` as one line for the shell."""
    return shlex.join(words)


def escapes(after: str) -> bool:
    """Whether a backslash before `after` stands for that character, and not for itself."""
    return True

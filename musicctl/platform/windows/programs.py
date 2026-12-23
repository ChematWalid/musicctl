"""How programs are called."""

from __future__ import annotations

import subprocess

EDITOR = "notepad"
"""When the user has not chosen one."""
INSTALLERS = {
    "winget": "winget install --id {}",
    "uv": "uv tool install {}",
    "pipx": "pipx install {}",
}
"""How each package manager installs something; those of the system come first."""


def command_line(words: list[str]) -> str:
    """`words` as one line for the shell."""
    return subprocess.list2cmdline(words)


def escapes(after: str) -> bool:
    """Whether a backslash before `after` stands for that character, and not for itself."""
    return after != "" and after in "\"'|;()"

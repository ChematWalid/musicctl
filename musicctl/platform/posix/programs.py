"""How programs are called."""

from __future__ import annotations

import shlex

EDITOR = "nano"
"""When the user has not chosen one."""
INSTALLERS = {
    "pacman": "sudo pacman -S {}",
    "apt": "sudo apt install {}",
    "dnf": "sudo dnf install {}",
    "zypper": "sudo zypper install {}",
    "brew": "brew install {}",
    "uv": "uv tool install {}",
    "pipx": "pipx install {}",
}
"""How each package manager installs something; those of the system come first."""


def command_line(words: list[str]) -> str:
    """`words` as one line for the shell."""
    return shlex.join(words)


def escapes(after: str) -> bool:
    """Whether a backslash before `after` stands for that character, and not for itself."""
    return True

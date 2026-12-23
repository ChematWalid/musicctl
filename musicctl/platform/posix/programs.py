"""How programs are called."""

from __future__ import annotations

import shlex
from pathlib import Path

from ..reading import read_text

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
UPDATERS = {
    "brew": ("/Cellar/", "brew upgrade {}"),
    "pacman": ("/usr/bin/", "sudo pacman -Syu {}"),
    "dnf": ("/usr/bin/", "sudo dnf upgrade {}"),
    "zypper": ("/usr/bin/", "sudo zypper update {}"),
}
"""What is in the path of a program that a package manager of the system has installed, and how it updates that."""
CLIPBOARD = (["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"])
"""What prints the text in it: Wayland, X11."""
SPOTDL_PROGRAMS = "~/.local/share/uv/tools/spotdl/bin"
"""Where uv has the programs that came with spotDL."""


def complete_path() -> None:
    """Let programs be found that were installed after this one, or a program that started it, began."""


def interpreter(program: Path) -> str | None:
    """The Python that a program written in it runs with (None: it does not say). Raises like `read_text`."""
    first_line = read_text(program, "ignore").partition("\n")[0]
    words = first_line.removeprefix("#!").split() if first_line.startswith("#!") else []
    return words[0] if words and Path(words[0]).is_file() else None


def command_line(words: list[str]) -> str:
    """`words` as one line for the shell."""
    return shlex.join(words)


def escapes(after: str) -> bool:
    """Whether a backslash before `after` stands for that character, and not for itself."""
    return True

"""How programs are called."""

from __future__ import annotations

import shlex
import stat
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
UNATTENDED: dict[str, tuple[str, ...]] = {"brew": (), "uv": (), "pipx": ()}
"""Those of `INSTALLERS` that ask for no password: musicctl can start them itself."""
DOWNLOADED = ""
DOWNLOADS: dict[str, tuple[str, str]] = {}
"""None: the package managers of the system have all of them."""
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
SEARCH: dict[str, str] = {}
"""What the environment has to say so that programs are only looked for on the PATH: nothing here."""
UNREADABLE_BROWSERS: tuple[str, ...] = ()
"""Browsers whose logins yt-dlp cannot read here."""
FOLDERS = ("~/.local/bin",)
"""Where uv and pipx put programs. What the desktop started often does not know it. Those of the system are on the PATH."""


def program_folders() -> list[str]:
    """Where programs may be that are not on the PATH of this process, as far as nobody else can put one there."""
    folders = [Path(folder).expanduser() for folder in FOLDERS]
    return [str(folder) for folder in folders if folder.is_dir() and not folder.stat().st_mode & stat.S_IWOTH]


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

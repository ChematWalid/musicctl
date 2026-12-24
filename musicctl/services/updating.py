"""How a program is brought up to date: the way it was installed."""

from __future__ import annotations

from pathlib import Path

from ..errors import UnreadableError
from ..platform.programs import UPDATERS, find_program, interpreter

TOOL_FOLDERS = {
    "/uv/tools/": "uv tool upgrade {}",
    "/pipx/venvs/": "pipx upgrade {}",
}
"""Where uv and pipx keep programs, each in a folder with its name, and how they update one."""
LARGEST_STARTER = 1024 * 1024
"""In bytes. A file that only starts a Python is much smaller."""


def _python(program: Path) -> str:
    """The Python that the program starts ("" if it does not say): on Windows only that tells of uv and pipx."""
    try:
        small = program.stat().st_size <= LARGEST_STARTER
        return Path((small and interpreter(program)) or "").as_posix()
    except (OSError, UnreadableError):
        return ""


def update_command(program: str, packages: dict[str, str]) -> str:
    """
    The command that updates `program` ("" if it is not known who installed it).

    `packages` has its name for the package managers. In a folder of uv or pipx, the folder has the name: yt-dlp may
    have come with spotDL.
    """
    path = Path(program)
    place = path.resolve().as_posix()
    for text in (place, _python(path)):
        for folder, command in TOOL_FOLDERS.items():
            if folder in text:
                return command.format(text.partition(folder)[2].partition("/")[0])
    for installer, (mark, command) in UPDATERS.items():
        if mark in place and installer in packages and find_program(installer):
            return command.format(packages[installer])
    return ""

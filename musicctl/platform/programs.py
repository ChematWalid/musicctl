"""How programs are found and called."""

import os
import shutil
import sys
from pathlib import Path

if sys.platform == "win32":
    from .windows.programs import (
        CLIPBOARD,
        DOWNLOADED,
        DOWNLOADS,
        EDITOR,
        INSTALLERS,
        SEARCH,
        SPOTDL_PROGRAMS,
        UNATTENDED,
        UNREADABLE_BROWSERS,
        UPDATERS,
        command_line,
        escapes,
        interpreter,
        program_folders,
    )
else:
    from .posix.programs import (
        CLIPBOARD,
        DOWNLOADED,
        DOWNLOADS,
        EDITOR,
        INSTALLERS,
        SEARCH,
        SPOTDL_PROGRAMS,
        UNATTENDED,
        UNREADABLE_BROWSERS,
        UPDATERS,
        command_line,
        escapes,
        interpreter,
        program_folders,
    )

__all__ = [
    "CLIPBOARD",
    "DOWNLOADED",
    "DOWNLOADS",
    "EDITOR",
    "INSTALLERS",
    "SPOTDL_PROGRAMS",
    "UNATTENDED",
    "UNREADABLE_BROWSERS",
    "UPDATERS",
    "command_line",
    "complete_path",
    "escapes",
    "find_program",
    "interpreter",
]


def complete_path() -> None:
    """
    Add the folders of programs that are not on the PATH, so that those that musicctl starts find them too.

    `musicctl serve` lives as long as the GUI: what is installed meanwhile is on the PATH of new programs only.
    """
    os.environ.update(SEARCH)
    path = os.environ.get("PATH", os.defpath)
    known = path.split(os.pathsep) if path else []
    new = [folder for folder in program_folders() if folder not in known and _is_there(Path(folder))]
    if new:
        os.environ["PATH"] = os.pathsep.join([*known, *dict.fromkeys(new)])


def _is_there(folder: Path) -> bool:
    return folder.is_absolute() and folder.is_dir()


def find_program(name: str, folder: str = "") -> str | None:
    """The path of the program `name`, on the PATH as it is now or else in `folder` (None: it is not installed)."""
    complete_path()
    return shutil.which(name) or (folder and shutil.which(name, path=str(Path(folder).expanduser()))) or None

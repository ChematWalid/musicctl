"""A musicctl that the installer of Windows installed: the next installer does all of it, without questions."""

from __future__ import annotations

from pathlib import Path

from ..platform.files import remove
from ..platform.processes import identity, start_apart
from ..platform.release import SETUP, setup_command
from .memory import ENDED


def files(version: str) -> list[str]:
    """The installer."""
    return [SETUP.format(version)]


def put(folder: Path, version: str, open_gui: bool) -> str:
    """
    Start the installer, and return the identity of the program that waits for its end.

    The installer ends every musicctl, this one too, so it runs apart from it. How it went is known afterwards: from
    the version that is there then, and from the code in the file `ENDED`.
    """
    ended = folder.parent / ENDED
    remove(ended, missing_ok=True)
    return identity(
        start_apart(setup_command(folder / SETUP.format(version), ended, open_gui), folder.parent)
    )

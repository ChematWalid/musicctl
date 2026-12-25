"""A musicctl that the installer of Windows installed: the next installer does all of it, without questions."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ..errors import MusicctlError
from ..platform.files import remove
from ..platform.processes import identity, start_apart
from ..platform.release import SETUP, setup_command
from .memory import ENDED, not_started


def files(version: str) -> list[str]:
    """The installer."""
    return [SETUP.format(version)]


def put(folder: Path, version: str, open_gui: Sequence[str]) -> str:
    """
    Start the installer, and return the identity of the program that waits for its end.

    The installer ends every musicctl, this one too, so it runs apart from it. How it went is known afterwards: from
    the version that is there then, and from what is in the file `ENDED`. Raises `MusicctlError` when nothing starts.
    """
    ended = folder.parent / ENDED
    remove(ended, missing_ok=True)
    command = setup_command(folder / SETUP.format(version), ended, open_gui)
    try:
        return identity(start_apart(command, folder.parent))
    except OSError as exc:
        raise MusicctlError(not_started(version, str(exc))) from exc

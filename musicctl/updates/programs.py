"""Running the programs that an update needs."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

from ..core import jobs
from ..errors import MusicctlError
from ..platform.programs import find_program

QUIETLY = {"PYTHONDONTWRITEBYTECODE": "1", "GIT_TERMINAL_PROMPT": "0", "NO_COLOR": "1"}
"""Nothing is written beside the code that is only tried, nobody is asked, and errors are plain text."""
LONGEST_REASON = 400
OF_ANOTHER_CLONE = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def needed(name: str) -> str:
    """The path of a program. Raises `MusicctlError` when it is not there."""
    if found := find_program(name):
        return found
    raise MusicctlError(f"{name} is needed for the update and was not found. Nothing was changed.")


def run(
    words: Sequence[object],
    what: str,
    more: dict[str, str] | None = None,
    folder: Path | None = None,
    apart: bool = False,
) -> str:
    """
    What a program prints.

    Args:
        what: What does not work when it fails, for the user.
        more: What its environment has besides that of this program.
        apart: Ctrl+C in the terminal does not reach it.

    Raises:
        MusicctlError: With the end of what it said.
    """
    environment = {name: value for name, value in os.environ.items() if name not in OF_ANOTHER_CLONE}
    try:
        done = jobs.run(
            [str(word) for word in words],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            errors="replace",
            env=environment | QUIETLY | (more or {}),
            cwd=folder,
            start_new_session=apart,
        )
    except OSError as exc:
        raise MusicctlError(f"{what}: {exc}") from exc
    if done.returncode == 0:
        return done.stdout
    said = " ".join((done.stderr or done.stdout).split())
    raise MusicctlError(f"{what}: {said[-LONGEST_REASON:] or f'it ended with {done.returncode}'}")

"""Players in the background: starting one, and whether it still runs. Issue #40 fills this in."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import IO

from ...errors import MusicctlError


def folders(state_dir: Path) -> list[Path]:
    """The folder for the players of this library, after those that it is in and that must be private too."""
    return [state_dir / "players"]


def start(
    command: list[str], environment: dict[str, str], folder: Path, output: IO[bytes] | None
) -> subprocess.Popen[bytes]:
    """Start a player with the lock of `folder`; with `output` in the background."""
    raise MusicctlError("Playing does not work on Windows yet.")


def alive(folder: Path) -> bool:
    """Whether any process of the player with this folder still runs."""
    return False


def owns(leader: int, background: bool, pid: int) -> bool:
    """Whether process `pid` belongs to the player that was started as `leader`."""
    return pid == leader


def end(leader: int, background: bool, force: bool) -> None:
    """Ask the player that was started as `leader` to end; with `force` it has no choice."""
    raise MusicctlError("Playing does not work on Windows yet.")


def read_output(output: IO[bytes]) -> bytes:
    """What a player in the background has printed so far."""
    raise MusicctlError("Playing does not work on Windows yet.")

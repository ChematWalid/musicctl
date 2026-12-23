"""
Players in the background: starting one, and whether it still runs.

A player holds the `lock` in its folder, as an inherited file, as long as any of its processes lives.
"""

from __future__ import annotations

import hashlib
import os
import signal
import subprocess
from contextlib import suppress
from pathlib import Path
from typing import IO

from .locks import take

LOCK = "lock"
SUPERVISOR = 'trap : TERM INT; "$@"; code=$?; /bin/rm -rf -- "$0"; exit $code'
"""Removes the player's folder however the player ends. The trap lets it outlive a signal to the group."""
MAX_OUTPUT = 1 << 20
STOPPED = -signal.SIGTERM
"""What `Popen` says of a player that `end` asked to end."""
NOT_HERE: tuple[str, ...] = ()
"""Players that there are for other systems only."""
ONLY_MPV = False
"""Whether no other player can be reached in the background."""


def folders(state_dir: Path) -> list[Path]:
    """The folder for the players of this library, after those that it is in and that must be private too."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime and Path(runtime).is_dir():
        library = hashlib.sha256(str(state_dir.absolute()).encode()).hexdigest()[:8]
        return [Path(runtime) / "musicctl", Path(runtime) / "musicctl" / library]
    return [state_dir / "players"]


def start(
    command: list[str], environment: dict[str, str], folder: Path, output: IO[bytes] | None
) -> subprocess.Popen[bytes]:
    """Start a player with the lock of `folder`; with `output` in the background."""
    with (folder / LOCK).open("w", encoding="utf-8") as lock:
        take(lock)
        if output is None:
            return subprocess.Popen(command, pass_fds=[lock.fileno()], env=environment)
        return subprocess.Popen(
            ["/bin/sh", "-c", SUPERVISOR, str(folder), *command],
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=output,
            pass_fds=[lock.fileno()],
            start_new_session=True,
            cwd="/",
            env=environment,
        )


def alive(folder: Path) -> bool:
    """Whether any process of the player with this folder still runs."""
    try:
        with (folder / LOCK).open(encoding="utf-8") as lock:
            take(lock, shared=True)
    except BlockingIOError:
        return True
    except FileNotFoundError:
        pass
    return False


def owns(folder: Path, leader: int, background: bool, pid: int) -> bool:
    """Whether process `pid` belongs to the player that was started as `leader`."""
    try:
        return pid == leader or (background and os.getsid(pid) == leader)
    except ProcessLookupError:
        return False


def end(folder: Path, leader: int, background: bool, force: bool) -> None:
    """Ask the player that was started as `leader` to end; with `force` it has no choice."""
    with suppress(ProcessLookupError):
        (os.killpg if background else os.kill)(leader, signal.SIGKILL if force else signal.SIGTERM)


def read_output(output: IO[bytes]) -> bytes:
    """
    What a player in the background has printed so far.

    The player writes at the same file offset, so this never moves it.
    """
    return os.pread(output.fileno(), MAX_OUTPUT, 0)

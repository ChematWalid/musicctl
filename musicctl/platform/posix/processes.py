"""Other programs: which one it is, and ending one with all that it started."""

from __future__ import annotations

import os
import signal
import subprocess
from contextlib import suppress
from pathlib import Path
from typing import Any

STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)
"""What ends a command in order."""
LONGEST_NAME = 15
"""Linux cuts the names of processes there."""


def identity(pid: int) -> str:
    """
    Identity of a process, also after a reboot or when its number is used again ("" when it has ended).

    A line is `pid (name) state ppid ... starttime`, where the name may contain anything.
    """
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        fields = stat.rpartition(")")[2].split()
    except OSError:
        return ""
    return f"{boot} {pid} {fields[19]}"


def low_priority() -> dict[str, Any]:
    """Options of `Popen` for a program that runs when nothing else wants to."""
    return {"preexec_fn": lambda: os.nice(19)}


def running(program: str) -> list[int]:
    """The processes of this user whose program is called `program`."""
    found = []
    for folder in Path("/proc").glob("[0-9]*"):
        with suppress(OSError):
            name = (folder / "comm").read_text(encoding="utf-8", errors="replace").rstrip("\n")
            if name == program[:LONGEST_NAME] and folder.stat().st_uid == os.getuid():
                found.append(int(folder.name))
    return found


def start_apart(command: list[str], folder: Path) -> int:
    """Start a program in `folder` that goes on when this one ends, and return its number."""
    nothing = subprocess.DEVNULL
    return subprocess.Popen(
        command, cwd=folder, stdin=nothing, stdout=nothing, stderr=nothing, start_new_session=True
    ).pid


class Family:
    """A program with all that it starts."""

    def options(self, wanted: dict[str, Any]) -> dict[str, Any]:
        """`wanted` and what else the `Popen` needs that starts it."""
        return wanted | {"start_new_session": True}

    def adopt(self, program: subprocess.Popen[str]) -> None:
        """Take over `program`, which was started with `options`."""
        self._leader = program.pid

    def end(self, folder: Path | None, before: set[str]) -> None:
        """
        Kill all of it, and delete the files in `folder` that it had not finished; those `before` stay.

        The processes are stopped first, so that nothing is finished or started meanwhile.
        """
        with suppress(ProcessLookupError):
            os.killpg(self._leader, signal.SIGSTOP)
            unfinished = self._unfinished(folder, before) if folder else set()
            os.killpg(self._leader, signal.SIGKILL)
            for path in unfinished:
                path.unlink(missing_ok=True)

    def _unfinished(self, folder: Path, before: set[str]) -> set[Path]:
        """
        New files in `folder` that the process group has open. Needs Linux's /proc.

        A line is `pid (name) state parent group ...`, where the name may contain anything.
        """
        found: set[Path] = set()
        for stat in Path("/proc").glob("[0-9]*/stat"):
            try:
                fields = stat.read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()
                if int(fields[2]) == self._leader:
                    found |= {Path(os.readlink(fd)) for fd in (stat.parent / "fd").iterdir()}
            except OSError:
                continue
        return {p for p in found if p.parent == folder and p.name not in before}

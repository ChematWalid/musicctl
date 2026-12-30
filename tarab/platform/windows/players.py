"""
Players in the background: starting one, and whether it still runs.

A player is in a job with the name of its folder. Only its own processes have the job open, as an
inherited handle, so the name is there exactly as long as any of them lives.
"""

from __future__ import annotations

import ctypes
import errno
import hashlib
import msvcrt
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import closing, contextmanager, suppress
from ctypes import wintypes
from pathlib import Path
from typing import IO

from ..folders import STATE
from ..ipc import address, connect
from ..programs import find_program
from . import processes

assert sys.platform == "win32"

kernel = processes.kernel

STOPPED = 0x40010004
"""What `Popen` says of a player that `end` asked to end."""
QUIT_SECONDS = 1.0
QUIT = b'{"command": ["quit", 4]}\n'
"""What a signal does on Linux."""
MAX_OUTPUT = 1 << 20
NOT_HERE = ("cliamp",)
"""Players that there are for other systems only."""
ONLY_MPV = True
"""Whether no other player can be reached in the background: VLC is not in the media controls."""
NOT_THERE = 2
JOB_QUERY, JOB_TERMINATE = 0x4, 0x8
QUERY_PROCESS = 0x1000
GENERIC_READ, SHARE_ALL = 0x80000000, 0x7

kernel.OpenJobObjectW.restype = kernel.ReOpenFile.restype = wintypes.HANDLE
kernel.OpenJobObjectW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
kernel.ReOpenFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]


def folders(state_dir: Path) -> list[Path]:
    """The folder for the players of this library, after those that it is in and that must be private too."""
    library = hashlib.sha256(str(state_dir.absolute()).encode()).hexdigest()[:8]
    every = Path(STATE).expanduser() / "players"
    return [every, every / library]


def start(
    command: list[str], environment: dict[str, str], folder: Path, output: IO[bytes] | None
) -> subprocess.Popen[bytes]:
    """
    Start a player with the lock of `folder`; with `output` in the background.

    Of mpv, `.com` is the one for the terminal; nobody needs it in the background.
    """
    program, *arguments = command
    found = (output and find_program(f"{program}.exe")) or find_program(program)
    if not found:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), program)
    job = kernel.CreateJobObjectW(None, _name(folder))
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        os.set_handle_inheritable(job, True)
        inherited = subprocess.STARTUPINFO(lpAttributeList={"handle_list": [job]})
        if output is None:
            player = subprocess.Popen(
                [found, *arguments],
                env=environment,
                startupinfo=inherited,
                creationflags=processes.CREATE_SUSPENDED,
            )
        else:
            player = subprocess.Popen(
                [found, *arguments],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=output,
                cwd=folder.anchor,
                env=environment,
                startupinfo=inherited,
                creationflags=processes.CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW,
            )
        processes.run_in_job(player, job)
        return player
    finally:
        kernel.CloseHandle(job)


def alive(folder: Path) -> bool:
    """Whether any process of the player with this folder still runs."""
    with _job(folder, JOB_QUERY) as job:
        return job is not None


def any_alive() -> bool:
    """Whether a player that musicctl started runs, for any library."""
    return any(alive(folder) for folder in (Path(STATE).expanduser() / "players").glob("*/*"))


def owns(folder: Path, leader: int, background: bool, pid: int) -> bool:
    """Whether process `pid` belongs to the player that was started as `leader`."""
    with _job(folder, JOB_QUERY) as job:
        process = kernel.OpenProcess(QUERY_PROCESS, False, pid)
        if not process:
            return False
        inside = wintypes.BOOL()
        try:
            return job is not None and bool(kernel.IsProcessInJob(process, job, inside)) and bool(inside)
        finally:
            kernel.CloseHandle(process)


def end(folder: Path, leader: int, background: bool, force: bool) -> None:
    """
    Ask the player that was started as `leader` to end; with `force` it has no choice.

    Other players than mpv cannot be asked, so they are ended.
    """
    if not force and _quit(address(folder)):
        return
    with _job(folder, JOB_TERMINATE) as job:
        if job:
            kernel.TerminateJobObject(job, STOPPED)


def _quit(mpv: Path) -> bool:
    """
    Ask mpv to quit, which may still take a while: it saves its place first. False if it cannot be asked.

    mpv must have read this before the connection ends.
    """
    try:
        with closing(connect(mpv, QUIT_SECONDS)) as connection:
            connection.sendall(QUIT)
            with suppress(OSError):
                while connection.recv(MAX_OUTPUT):
                    pass
    except OSError:
        return False
    return True


def read_output(output: IO[bytes]) -> bytes:
    """
    What a player in the background has printed so far.

    The player writes at the same file offset, so this never moves it: it has a handle of its own.
    """
    handle = kernel.ReOpenFile(msvcrt.get_osfhandle(output.fileno()), GENERIC_READ, SHARE_ALL, 0)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    with os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY), "rb") as file:
        return file.read(MAX_OUTPUT)


def _name(folder: Path) -> str:
    """It is valid in all sessions of the user."""
    return f"Global\\musicctl-{folder.name}"


@contextmanager
def _job(folder: Path, access: int) -> Iterator[int | None]:
    """The job of the player with this folder; None when it has ended."""
    job = kernel.OpenJobObjectW(access, False, _name(folder))
    if not job and (error := ctypes.get_last_error()) != NOT_THERE:
        raise ctypes.WinError(error)
    try:
        yield job
    finally:
        if job:
            kernel.CloseHandle(job)

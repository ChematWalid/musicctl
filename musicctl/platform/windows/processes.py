"""Other programs: which one it is, and ending one with all that it started."""

from __future__ import annotations

import ctypes
import signal
import subprocess
import sys
import weakref
from ctypes import wintypes
from pathlib import Path
from typing import Any

from ..files import remove

assert sys.platform == "win32"

STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGBREAK)
"""What ends a command in order; SIGBREAK also comes when the console is closed."""

QUERY_AND_WAIT = 0x1000 | 0x100000
SUSPEND_RESUME = 0x0800
STILL_RUNS = 0x102
CREATE_SUSPENDED = 0x4
PROCESS_LIST = 3
MAX_PROCESSES = 1024
GENERIC_READ = 0x80000000
OPEN_EXISTING = 3
SHARING_VIOLATION = 32
ALL_PROCESSES = 0x2
NO_FILE = ctypes.c_void_p(-1).value

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_nt = ctypes.WinDLL("ntdll")
kernel.OpenProcess.restype = kernel.CreateJobObjectW.restype = kernel.CreateFileW.restype = wintypes.HANDLE
kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4]
kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel.QueryInformationJobObject.argtypes = [
    *(wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
]
kernel.CreateFileW.argtypes = [
    *(wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p),
    *(wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE),
]
kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
_nt.NtSuspendProcess.argtypes = _nt.NtResumeProcess.argtypes = [wintypes.HANDLE]


class _Entry(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("pid", wintypes.DWORD),
        ("heap", ctypes.c_size_t),
        ("module", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD),
        ("priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("program", wintypes.WCHAR * 260),
    )


class _ProcessList(ctypes.Structure):
    _fields_ = (
        ("assigned", wintypes.DWORD),
        ("listed", wintypes.DWORD),
        ("numbers", ctypes.c_size_t * MAX_PROCESSES),
    )


def parents() -> dict[int, tuple[int, str]]:
    """Every process: the one that started it, and the name of its program."""
    listing = kernel.CreateToolhelp32Snapshot(ALL_PROCESSES, 0)
    if listing == NO_FILE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry, found = _Entry(size=ctypes.sizeof(_Entry)), {}
        more = kernel.Process32FirstW(listing, ctypes.byref(entry))
        while more:
            found[entry.pid] = entry.parent, entry.program.lower()
            more = kernel.Process32NextW(listing, ctypes.byref(entry))
        return found
    finally:
        kernel.CloseHandle(listing)


def identity(pid: int) -> str:
    """Identity of a process, also after a reboot or when its number is used again ("" when it has ended)."""
    process = kernel.OpenProcess(QUERY_AND_WAIT, False, pid)
    if not process:
        return ""
    try:
        began, *others = (wintypes.FILETIME() for _ in range(4))
        if kernel.WaitForSingleObject(process, 0) != STILL_RUNS:
            return ""
        if not kernel.GetProcessTimes(process, began, *others):
            return ""
        return f"windows {pid} {began.dwHighDateTime << 32 | began.dwLowDateTime}"
    finally:
        kernel.CloseHandle(process)


def low_priority() -> dict[str, Any]:
    """Options of `Popen` for a program that runs when nothing else wants to."""
    return {"creationflags": subprocess.IDLE_PRIORITY_CLASS}


def running(program: str) -> list[int]:
    """The processes whose program is called `program`."""
    return [pid for pid, (_parent, name) in parents().items() if name == program.lower()]


def start_apart(command: list[str], folder: Path) -> int:
    """
    Start a program in `folder` that goes on when this one ends, and return its number.

    It has a hidden console of its own, as that of this program ends with it. It leaves the job that this program may
    be in, unless Windows does not allow that.
    """
    apart = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    nothing = subprocess.DEVNULL
    for flags in (apart | subprocess.CREATE_BREAKAWAY_FROM_JOB, apart):
        try:
            return subprocess.Popen(
                command, cwd=folder, stdin=nothing, stdout=nothing, stderr=nothing, creationflags=flags
            ).pid
        except PermissionError:
            if flags == apart:
                raise
    raise AssertionError("unreachable")


def run_in_job(program: subprocess.Popen[Any], job: int) -> None:
    """Let `program`, which was started with `CREATE_SUSPENDED`, run in `job` with all that it starts."""
    process = int(program._handle)  # type: ignore[attr-defined]
    if not job or not kernel.AssignProcessToJobObject(job, process):
        error = ctypes.WinError(ctypes.get_last_error())
        program.kill()
        raise error
    _nt.NtResumeProcess(process)


class Family:
    """A program with all that it starts: a job object."""

    def options(self, wanted: dict[str, Any]) -> dict[str, Any]:
        """`wanted` and what else the `Popen` needs that starts it: it waits until `adopt` has it."""
        return wanted | {"creationflags": wanted.get("creationflags", 0) | CREATE_SUSPENDED}

    def adopt(self, program: subprocess.Popen[str]) -> None:
        """Take over `program`, which was started with `options`."""
        self._job = kernel.CreateJobObjectW(None, None)
        if self._job:
            weakref.finalize(self, kernel.CloseHandle, self._job)
        run_in_job(program, self._job)

    def end(self, folder: Path | None, before: set[str]) -> None:
        """
        Kill all of it, and delete the files in `folder` that it had not finished; those `before` stay.

        The processes are stopped first, so that nothing is finished or started meanwhile.
        """
        self._suspend()
        new = [p for p in folder.iterdir() if p.name not in before] if folder else []
        unfinished = [path for path in new if _is_open(path)]
        kernel.TerminateJobObject(self._job, 1)
        for path in unfinished:
            remove(path, missing_ok=True)

    def _suspend(self) -> None:
        found = _ProcessList()
        size = ctypes.sizeof(found)
        kernel.QueryInformationJobObject(self._job, PROCESS_LIST, ctypes.byref(found), size, None)
        for pid in found.numbers[: found.listed]:
            if process := kernel.OpenProcess(SUSPEND_RESUME, False, pid):
                _nt.NtSuspendProcess(process)
                kernel.CloseHandle(process)


def _is_open(path: Path) -> bool:
    """Whether a program has the file open."""
    file = kernel.CreateFileW(str(path), GENERIC_READ, 0, None, OPEN_EXISTING, 0, None)
    if file == NO_FILE:
        return ctypes.get_last_error() == SHARING_VIOLATION
    kernel.CloseHandle(file)
    return False

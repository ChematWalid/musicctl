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
NO_FILE = ctypes.c_void_p(-1).value

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_nt = ctypes.WinDLL("ntdll")
_kernel.OpenProcess.restype = _kernel.CreateJobObjectW.restype = _kernel.CreateFileW.restype = wintypes.HANDLE
_kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_kernel.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4]
_kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel.QueryInformationJobObject.argtypes = [
    *(wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
]
_kernel.CreateFileW.argtypes = [
    *(wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p),
    *(wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE),
]
_nt.NtSuspendProcess.argtypes = _nt.NtResumeProcess.argtypes = [wintypes.HANDLE]


class _ProcessList(ctypes.Structure):
    _fields_ = (
        ("assigned", wintypes.DWORD),
        ("listed", wintypes.DWORD),
        ("numbers", ctypes.c_size_t * MAX_PROCESSES),
    )


def identity(pid: int) -> str:
    """Identity of a process, also after a reboot or when its number is used again ("" when it has ended)."""
    process = _kernel.OpenProcess(QUERY_AND_WAIT, False, pid)
    if not process:
        return ""
    try:
        began, *others = (wintypes.FILETIME() for _ in range(4))
        if _kernel.WaitForSingleObject(process, 0) != STILL_RUNS:
            return ""
        if not _kernel.GetProcessTimes(process, began, *others):
            return ""
        return f"windows {pid} {began.dwHighDateTime << 32 | began.dwLowDateTime}"
    finally:
        _kernel.CloseHandle(process)


def low_priority() -> dict[str, Any]:
    """Options of `Popen` for a program that runs when nothing else wants to."""
    return {"creationflags": subprocess.IDLE_PRIORITY_CLASS}


class Family:
    """A program with all that it starts: a job object."""

    def options(self, wanted: dict[str, Any]) -> dict[str, Any]:
        """`wanted` and what else the `Popen` needs that starts it: it waits until `adopt` has it."""
        return wanted | {"creationflags": wanted.get("creationflags", 0) | CREATE_SUSPENDED}

    def adopt(self, program: subprocess.Popen[str]) -> None:
        """Take over `program`, which was started with `options`."""
        self._job = _kernel.CreateJobObjectW(None, None)
        if self._job:
            weakref.finalize(self, _kernel.CloseHandle, self._job)
        process = int(program._handle)  # type: ignore[attr-defined]
        try:
            if not self._job or not _kernel.AssignProcessToJobObject(self._job, process):
                raise ctypes.WinError(ctypes.get_last_error())
        except OSError:
            program.kill()
            raise
        _nt.NtResumeProcess(process)

    def end(self, folder: Path | None, before: set[str]) -> None:
        """Kill all of it, and delete the files in `folder` that it had not finished; those `before` stay."""
        self._suspend()  # nothing may be finished or started while we look
        new = [p for p in folder.iterdir() if p.name not in before] if folder else []
        unfinished = [path for path in new if _is_open(path)]
        _kernel.TerminateJobObject(self._job, 1)
        for path in unfinished:
            remove(path, missing_ok=True)

    def _suspend(self) -> None:
        found = _ProcessList()
        size = ctypes.sizeof(found)
        _kernel.QueryInformationJobObject(self._job, PROCESS_LIST, ctypes.byref(found), size, None)
        for pid in found.numbers[: found.listed]:
            if process := _kernel.OpenProcess(SUSPEND_RESUME, False, pid):
                _nt.NtSuspendProcess(process)
                _kernel.CloseHandle(process)


def _is_open(path: Path) -> bool:
    """Whether a program has the file open."""
    file = _kernel.CreateFileW(str(path), GENERIC_READ, 0, None, OPEN_EXISTING, 0, None)
    if file == NO_FILE:
        return ctypes.get_last_error() == SHARING_VIOLATION
    _kernel.CloseHandle(file)
    return False

"""Talking to a program on this computer that waits at an address."""

import sys

if sys.platform == "win32":
    from .windows.ipc import address, connect, problem, waits
else:
    from .posix.ipc import address, connect, problem, waits

__all__ = ["address", "connect", "problem", "waits"]

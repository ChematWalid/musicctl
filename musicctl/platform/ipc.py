"""Talking to a program on this computer that waits at an address in a folder."""

import sys

if sys.platform == "win32":
    from .windows.ipc import MAX_ADDRESS, connect
else:
    from .posix.ipc import MAX_ADDRESS, connect

__all__ = ["MAX_ADDRESS", "connect"]

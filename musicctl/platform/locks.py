"""Locking a file, so that one process at a time does something."""

import sys

if sys.platform == "win32":
    from .windows.locks import holder, release, take
else:
    from .posix.locks import holder, release, take

__all__ = ["holder", "release", "take"]

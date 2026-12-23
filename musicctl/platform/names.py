"""What a file may be called."""

import sys

if sys.platform == "win32":
    from .windows.names import allowed, same_file, usable
else:
    from .posix.names import allowed, same_file, usable

__all__ = ["allowed", "same_file", "usable"]

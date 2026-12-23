"""Players in the background: starting one, and whether it still runs."""

import sys

if sys.platform == "win32":
    from .windows.players import alive, end, folders, owns, read_output, start
else:
    from .posix.players import alive, end, folders, owns, read_output, start

__all__ = ["alive", "end", "folders", "owns", "read_output", "start"]

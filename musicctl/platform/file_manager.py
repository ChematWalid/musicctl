"""Shows a file in the file manager of the desktop."""

import sys

if sys.platform == "win32":
    from .windows.file_manager import reveal
else:
    from .posix.file_manager import reveal

__all__ = ["reveal"]

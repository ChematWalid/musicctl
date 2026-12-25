"""Where the fonts of this computer are."""

import sys

if sys.platform == "win32":
    from .windows.fonts import font_files
else:
    from .posix.fonts import font_files

__all__ = ["font_files"]

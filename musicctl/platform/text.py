"""The encoding of what is read and printed."""

import sys

if sys.platform == "win32":
    from .windows.text import reader_left, use_utf8
else:
    from .posix.text import reader_left, use_utf8

__all__ = ["reader_left", "use_utf8"]

"""The encoding of what is read and printed."""

import sys

if sys.platform == "win32":
    from .windows.text import use_utf8
else:
    from .posix.text import use_utf8

__all__ = ["use_utf8"]

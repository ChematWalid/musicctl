"""How programs are called."""

import sys

if sys.platform == "win32":
    from .windows.programs import EDITOR, command_line
else:
    from .posix.programs import EDITOR, command_line

__all__ = ["EDITOR", "command_line"]

"""How programs are called."""

import sys

if sys.platform == "win32":
    from .windows.programs import EDITOR, command_line, escapes
else:
    from .posix.programs import EDITOR, command_line, escapes

__all__ = ["EDITOR", "command_line", "escapes"]

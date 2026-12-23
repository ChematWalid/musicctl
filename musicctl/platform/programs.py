"""How programs are called."""

import sys

if sys.platform == "win32":
    from .windows.programs import EDITOR, INSTALLERS, command_line, escapes
else:
    from .posix.programs import EDITOR, INSTALLERS, command_line, escapes

__all__ = ["EDITOR", "INSTALLERS", "command_line", "escapes"]

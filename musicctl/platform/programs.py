"""How programs are called."""

import sys

if sys.platform == "win32":
    from .windows.programs import (
        CLIPBOARD,
        EDITOR,
        INSTALLERS,
        SPOTDL_PROGRAMS,
        UPDATERS,
        command_line,
        complete_path,
        escapes,
        interpreter,
    )
else:
    from .posix.programs import (
        CLIPBOARD,
        EDITOR,
        INSTALLERS,
        SPOTDL_PROGRAMS,
        UPDATERS,
        command_line,
        complete_path,
        escapes,
        interpreter,
    )

__all__ = [
    "CLIPBOARD",
    "EDITOR",
    "INSTALLERS",
    "SPOTDL_PROGRAMS",
    "UPDATERS",
    "command_line",
    "complete_path",
    "escapes",
    "interpreter",
]

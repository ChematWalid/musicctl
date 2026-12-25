"""What a release has for this system, where the GUI is, and how the installer is started."""

import sys

if sys.platform == "win32":
    from .windows.release import GUI_ARCHIVE, SETUP, gui, setup_command
else:
    from .posix.release import GUI_ARCHIVE, SETUP, gui, setup_command

__all__ = ["GUI_ARCHIVE", "SETUP", "gui", "setup_command"]

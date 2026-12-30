"""Links besides hard links."""

import sys

if sys.platform == "win32":
    from .windows.links import can_link, no_symlinks, symlink
else:
    from .posix.links import can_link, no_symlinks, symlink

__all__ = ["can_link", "no_symlinks", "symlink"]

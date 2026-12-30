"""Links besides hard links."""

from __future__ import annotations

import os
from pathlib import Path


def symlink(source: Path, link: Path) -> bool:
    """Make `link` a relative symbolic link to `source`; False when this user may not make any."""
    os.symlink(os.path.relpath(source, link.parent), link)
    return True


def can_link(source: Path, folder: Path) -> bool:
    """Whether `folder` can have links to `source`."""
    return True


def no_symlinks() -> str:
    """Why this user cannot make symbolic links ("": it is possible)."""
    return ""

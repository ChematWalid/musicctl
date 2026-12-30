"""How Tarab starts itself again."""

from __future__ import annotations

import sys
from pathlib import Path

from ..platform.former import NAME as FORMER


def command_name() -> str:
    """What the version is said of: an update of 0.4.2 or older only knows the answer of `musicctl`."""
    return FORMER if Path(sys.argv[0]).stem == FORMER else "tarab"


def own_command() -> list[str]:
    """The words before the arguments. Packed for Windows, Tarab is its own program and has no `python`."""
    return [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "tarab"]

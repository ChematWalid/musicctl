"""How musicctl starts itself again."""

from __future__ import annotations

import sys


def own_command() -> list[str]:
    """The words before the arguments. Packed for Windows, musicctl is its own program and has no `python`."""
    return [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "musicctl"]

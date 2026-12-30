"""Whether an update was stopped in the middle, which each start of musicctl asks: so this needs nothing else."""

from __future__ import annotations

import sys
from pathlib import Path

MARK = "musicctl-update.json"


def environment() -> Path:
    """The folder that this Python runs in."""
    return Path(sys.prefix)


def is_marked() -> bool:
    """Whether the new environment is in place, but not yet all that belongs to it."""
    return (environment() / MARK).exists()

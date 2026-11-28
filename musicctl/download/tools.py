"""Locating external executables."""

from __future__ import annotations

import shutil
from pathlib import Path


def find_bin(name: str, extra_candidates: tuple[str, ...] = ()) -> str:
    """Return the first existing path for `name` on PATH or in `extra_candidates`."""
    for candidate in (shutil.which(name), *extra_candidates):
        if candidate and Path(candidate).is_file():
            return candidate
    raise FileNotFoundError(f"Required executable '{name}' not found in PATH.")

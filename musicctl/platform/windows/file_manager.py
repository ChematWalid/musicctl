"""Shows a file in the Explorer. Issue #40 fills this in."""

from __future__ import annotations

from pathlib import Path

from ...errors import MusicctlError


def reveal(file: Path) -> bool:
    """Open the folder of `file` with the file selected. Returns whether it is selected."""
    raise MusicctlError("Showing a file in its folder does not work on Windows yet.")

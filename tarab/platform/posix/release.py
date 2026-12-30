"""What a release has for this system, and where the GUI is."""

from __future__ import annotations

import platform
from collections.abc import Sequence
from pathlib import Path

from ..former import NAME

GUI_ARCHIVE = f"tarab-gui-{{}}-{platform.machine()}-linux.tar.gz"
"""The file with the GUI, where `{}` stands for the version."""
SETUP = ""
"""There is no installer."""


def gui() -> Path:
    """Where `gui/install.sh` puts the GUI, or that of musicctl while there is no other."""
    folder = Path("~/.local/bin").expanduser()
    present, before = folder / "tarab-gui", folder / f"{NAME}-gui"
    return present if present.is_file() or not before.is_file() else before


def setup_command(setup: Path, ended: Path, open_gui: Sequence[str]) -> list[str]:
    """Only Windows has an installer."""
    raise NotImplementedError

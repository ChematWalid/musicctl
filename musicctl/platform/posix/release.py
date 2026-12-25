"""What a release has for this system, and where the GUI is."""

from __future__ import annotations

import platform
from collections.abc import Sequence
from pathlib import Path

GUI_ARCHIVE = f"musicctl-gui-{{}}-{platform.machine()}-linux.tar.gz"
"""The file with the GUI, where `{}` stands for the version."""
SETUP = ""
"""There is no installer."""


def gui() -> Path:
    """Where `gui/install.sh` puts the GUI."""
    return Path("~/.local/bin/musicctl-gui").expanduser()


def setup_command(setup: Path, ended: Path, open_gui: Sequence[str]) -> list[str]:
    """Only Windows has an installer."""
    raise NotImplementedError

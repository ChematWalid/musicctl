"""Where the fonts of this computer are."""

from __future__ import annotations

import os
from pathlib import Path


def font_files() -> list[Path]:
    """All files in the folders of Windows: that for everybody, and that of the user."""
    everybody = Path(os.environ.get("SYSTEMROOT") or "C:/Windows") / "Fonts"
    own = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Microsoft/Windows/Fonts"
    return [file for folder in (everybody, own) if folder.is_dir() for file in sorted(folder.iterdir())]

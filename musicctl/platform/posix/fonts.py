"""Where the fonts of this computer are."""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger("musicctl")

ASK = ["fc-list", "-f", "%{family[0]}\t%{file}\n", ":lang=en"]
"""Those that can write English, as programs see them: some may be excluded."""
ASK_SECONDS = 20


def font_files() -> list[Path]:
    """One file of each family that has Latin letters; without fontconfig all files in the usual folders."""
    try:
        said = subprocess.run(ASK, capture_output=True, encoding="utf-8", check=True, timeout=ASK_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug("fc-list does not tell the fonts: %s", exc)
        return [file for folder in _folders() for file in sorted(folder.rglob("*")) if file.is_file()]
    pairs = [line.split("\t", 1) for line in sorted(said.stdout.splitlines(), reverse=True) if "\t" in line]
    return sorted(Path(file) for file in dict(pairs).values())


def _folders() -> list[Path]:
    data = Path(os.environ.get("XDG_DATA_HOME") or "~/.local/share").expanduser()
    return [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), data / "fonts", Path.home() / ".fonts"]

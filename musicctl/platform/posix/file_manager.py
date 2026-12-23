"""Shows a file in the file manager of the desktop."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from ...errors import MusicctlError
from .media import BUS_ERRORS, busctl

log = logging.getLogger("musicctl")

NAME = "org.freedesktop.FileManager1"
OBJECT = "/org/freedesktop/FileManager1"
OPEN_TIMEOUT = 10


def reveal(file: Path) -> bool:
    """
    Open the folder of `file` in the file manager, with the file selected where the desktop can do that.

    Some file managers stay in the foreground: then it is open.

    Returns:
        Whether it is selected.

    Raises:
        MusicctlError: Neither the file manager nor `xdg-open` could be asked.
    """
    try:
        busctl("call", NAME, OBJECT, NAME, "ShowItems", "ass", "1", file.as_uri(), "")
    except BUS_ERRORS as exc:
        log.debug("No file manager on the session bus: %s", exc)
    else:
        return True
    try:
        subprocess.run(["xdg-open", str(file.parent)], check=True, capture_output=True, timeout=OPEN_TIMEOUT)
    except subprocess.TimeoutExpired:
        pass
    except (OSError, subprocess.CalledProcessError) as exc:
        raise MusicctlError(f"Cannot open the folder {file.parent}: {exc}") from exc
    return False

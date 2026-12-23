"""Locating external executables."""

from __future__ import annotations

import shutil
from pathlib import Path

from ..errors import MusicctlError
from ..platform.programs import SPOTDL_PROGRAMS


def find_bin(name: str, folder: str = "") -> str:
    """The path of the program `name`, on PATH or else in `folder`."""
    found = shutil.which(name) or (folder and shutil.which(name, path=str(Path(folder).expanduser())))
    if found:
        return found
    raise FileNotFoundError(f"Required executable '{name}' not found in PATH.")


def find_ytdlp() -> str:
    """Path of yt-dlp, also when only spotDL brought it."""
    try:
        return find_bin("yt-dlp", SPOTDL_PROGRAMS)
    except FileNotFoundError as exc:
        raise MusicctlError("yt-dlp is not installed. Install it with: uv tool install yt-dlp") from exc

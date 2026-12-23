"""Locating external executables."""

from __future__ import annotations

import shutil
from pathlib import Path

from ..errors import MusicctlError


def find_bin(name: str, extra_candidates: tuple[str, ...] = ()) -> str:
    """Return the first existing path for `name` on PATH or in `extra_candidates`."""
    for candidate in (shutil.which(name), *extra_candidates):
        if candidate and Path(candidate).is_file():
            return candidate
    raise FileNotFoundError(f"Required executable '{name}' not found in PATH.")


def find_ytdlp() -> str:
    """Path of yt-dlp, also when only spotDL brought it."""
    try:
        return find_bin("yt-dlp", (str(Path("~/.local/share/uv/tools/spotdl/bin/yt-dlp").expanduser()),))
    except FileNotFoundError as exc:
        raise MusicctlError("yt-dlp is not installed. Install it with: uv tool install yt-dlp") from exc

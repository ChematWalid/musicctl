"""Locating external executables."""

from __future__ import annotations

from ..errors import MusicctlError
from ..platform.programs import SPOTDL_PROGRAMS, find_program


def find_bin(name: str, folder: str = "") -> str:
    """The path of the program `name`, on the PATH or else in `folder`. Raises `MusicctlError` without it."""
    if found := find_program(name, folder):
        return found
    raise MusicctlError(f"{name} is not installed.", action="install_programs")


def find_ytdlp() -> str:
    """Path of yt-dlp, also when only spotDL brought it."""
    return find_bin("yt-dlp", SPOTDL_PROGRAMS)


def find_ffmpeg() -> str:
    """Path of ffmpeg, which yt-dlp can only use together with its ffprobe."""
    find_bin("ffprobe")
    return find_bin("ffmpeg")

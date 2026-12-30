"""Locating external executables."""

from __future__ import annotations

from ..errors import ProgramMissingError
from ..platform.programs import SPOTDL_PROGRAMS, find_program


def find_bin(name: str, folder: str = "", brought_by: str = "") -> str:
    """
    The path of the program `name`, on the PATH or else in `folder`.

    Raises:
        ProgramMissingError: Without it; `brought_by` is the program it comes with, if it is none of its own.
    """
    if found := find_program(name, folder):
        return found
    raise ProgramMissingError(f"{name} is not installed.", program=brought_by or name)


def find_ytdlp() -> str:
    """Path of yt-dlp, also when only spotDL brought it."""
    return find_bin("yt-dlp", SPOTDL_PROGRAMS)


def find_ffmpeg() -> str:
    """Path of ffmpeg, which yt-dlp can only use together with its ffprobe."""
    find_bin("ffprobe", brought_by="ffmpeg")
    return find_bin("ffmpeg")

"""The settings of downloads: `[download]`."""

from __future__ import annotations

from ..core.config import config_from_dict
from ..download.ytdlp import AUDIO_FORMATS, LOSSLESS
from . import choices
from .base import Needs, Setting

NOTHING = config_from_dict({})
"""What holds without a config file."""
YOUTUBE_LOGIN = (
    "Only when YouTube refuses downloads again and again. Choose a browser where you are logged in, or a file with "
    "cookies. YouTube then sees your account, and can block it for many downloads."
)
DOWNLOADS = [
    Setting("download.format", "choice", "Audio format", NOTHING.audio_format, choices=choices.audio_formats),
    Setting(
        "download.bitrate",
        "choice",
        "Quality",
        NOTHING.bitrate,
        example=NOTHING.bitrate,
        choices=choices.bitrates,
        others=True,
        needs=Needs("download.format", tuple(name for name in AUDIO_FORMATS if name not in LOSSLESS)),
    ),
    Setting(
        "download.cookies",
        "choice",
        "Cookies for YouTube",
        "",
        YOUTUBE_LOGIN,
        example="~/cookies.txt",
        path="file",
        choices=choices.youtube_logins,
        others=True,
    ),
    Setting(
        "download.audio_providers",
        "lines",
        "Where spotDL looks for the sound",
        [],
        "Tried in order. Without any, spotDL decides.",
        advanced=True,
        choices=choices.audio_providers,
        others=True,
    ),
    Setting(
        "download.lyrics_providers",
        "lines",
        "Where spotDL looks for lyrics",
        [],
        "Tried in order. Without any, spotDL decides.",
        advanced=True,
        choices=choices.lyrics_providers,
        others=True,
    ),
    Setting(
        "download.threads",
        "number",
        "Downloads at the same time",
        None,
        "Not set: spotDL decides.",
        advanced=True,
        min=1,
    ),
    Setting(
        "download.restrict",
        "text",
        "Characters in file names",
        "none",
        "The option --restrict of spotDL: strict, ascii or none.",
        advanced=True,
    ),
    Setting("download.extra_args", "lines", "More options for spotDL", [], "One per line.", advanced=True),
]

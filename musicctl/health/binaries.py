"""External programs needed by the configured features."""

from __future__ import annotations

import shutil

from ..app import App
from ..download.spotdl_env import find_spotdl
from ..errors import MusicctlError
from ..sinks.base import options
from .base import CHECKS, Finding, NoFix

REQUIRED = {"yt-dlp": "YouTube downloads", "ffprobe": "audio metadata"}
"""Program: what for."""
SINK_BINARIES = {"cliamp": "cliamp", "mpd": "rmpc"}


class BinariesCheck(NoFix):
    """spotdl, yt-dlp, ffprobe and the programs of enabled sinks are installed."""

    name = "binaries"
    description = "Required external programs are installed"

    def run(self, app: App) -> list[Finding]:
        """Report each missing program."""
        findings = [
            Finding(self.name, "error", f"{binary} not found (needed for {why})", action="install_programs")
            for binary, why in REQUIRED.items()
            if shutil.which(binary) is None
        ]
        try:
            find_spotdl()
        except MusicctlError:
            findings.append(
                Finding(
                    self.name,
                    "error",
                    "spotdl not found (needed for Spotify sync and downloads)",
                    action="install_programs",
                )
            )
        for sink in app.sinks:
            binary = SINK_BINARIES.get(sink.name)
            if sink.name == "device" and options(app.cfg, "device").get("transcode"):
                binary = "ffmpeg"
            if binary and shutil.which(binary) is None:
                findings.append(
                    Finding(
                        self.name, "warning", f"sink '{sink.name}' is enabled but {binary} is not installed"
                    )
                )
        return findings


CHECKS.register("binaries", BinariesCheck())

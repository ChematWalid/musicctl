"""The login that YouTube sees when yt-dlp asks: `[download] cookies`, a browser or a file. Nothing until it is chosen."""

from __future__ import annotations

import shlex
from pathlib import Path

from ..core.config import MusicConfig
from ..errors import MusicctlError
from ..platform.programs import UNREADABLE_BROWSERS

BROWSERS = ("firefox", "chrome", "chromium", "brave", "edge", "opera", "vivaldi")
"""Whose logins yt-dlp can read. A profile may follow, as in `firefox:work`."""
UNREADABLE = "Windows does not let other programs read its logins"


def _chosen(cfg: MusicConfig) -> tuple[str, str] | None:
    """The option of yt-dlp without its dashes, and its value."""
    chosen = str(cfg.section("download").get("cookies") or "").strip()
    if not chosen:
        return None
    browser = chosen.partition(":")[0].partition("+")[0]
    if browser in UNREADABLE_BROWSERS:
        raise MusicctlError(f"{browser.title()} cannot be used: {UNREADABLE}.", action="edit_settings")
    if browser in BROWSERS:
        return "cookies-from-browser", chosen
    file = Path(chosen).expanduser()
    if not file.is_file():
        raise MusicctlError("The file with your login for YouTube is not there.", action="edit_settings")
    return "cookies", str(file)


def for_ytdlp(cfg: MusicConfig) -> list[str]:
    """Options for yt-dlp."""
    chosen = _chosen(cfg)
    return [f"--{chosen[0]}", chosen[1]] if chosen else []


def for_spotdl(cfg: MusicConfig) -> list[str]:
    """Options for spotDL, which hands them on to yt-dlp."""
    chosen = _chosen(cfg)
    return [f"--yt-dlp-args={shlex.join([f'--{chosen[0]}', chosen[1]])}"] if chosen else []


def for_mpv(cfg: MusicConfig) -> list[str]:
    """Options for mpv, which does the same."""
    chosen = _chosen(cfg)
    return [f"--ytdl-raw-options-append={chosen[0]}={chosen[1]}"] if chosen else []

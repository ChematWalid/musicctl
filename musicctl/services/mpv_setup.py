"""What mpv is told when it starts: the saved settings, its socket, and what only it can do."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

from ..core.config import MusicConfig
from ..download.tools import find_ytdlp
from ..errors import MusicctlError
from . import last_played
from .place import Place
from .player_settings import PlayerSettings

MAX_SOCKET_PATH = 107  # Linux limit


def mpv_options(settings: PlayerSettings) -> list[str]:
    """What tells mpv the `settings` that were chosen."""
    options = [] if settings.volume is None else [f"--volume={settings.volume}"]
    if settings.muted is not None:
        options.append(f"--mute={'yes' if settings.muted else 'no'}")
    if settings.repeat is not None:
        options.append(f"--loop-playlist={'inf' if settings.repeat == 'all' else 'no'}")
        options.append(f"--loop-file={'inf' if settings.repeat == 'one' else 'no'}")
    return options


def mpv_setup(
    cfg: MusicConfig, folder: Path, place: Place, settings: PlayerSettings, background: bool
) -> tuple[list[str], dict[str, str]]:
    """Options and environment for what only mpv can do; its script gets the place from a file in `folder`."""
    (folder / "place.json").write_text(last_played.dumps(place), encoding="utf-8")
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    environment = {
        "MUSICCTL_PLACE": str(folder / "place.json"),
        "MUSICCTL_LAST_PLAYED": str(cfg.state_dir.absolute() / last_played.FILENAME),
    }
    options = [f"--script={last_played.SCRIPT}", "--shuffle=no", *mpv_options(settings)]
    return [*options, *_socket_option(folder, background)], environment


def _socket_option(folder: Path, background: bool) -> list[str]:
    socket = folder / "mpv.sock"
    if len(os.fsencode(socket)) <= MAX_SOCKET_PATH:
        return [f"--input-ipc-server={socket}"]
    if background:
        raise MusicctlError(f"The path of mpv's control socket is too long ({socket}): set XDG_RUNTIME_DIR.")
    return []


def preview_setup(folder: Path, settings: PlayerSettings, background: bool) -> list[str]:
    """Options to stream links through yt-dlp and leave nothing behind, whatever mpv's own configuration says."""
    options = [
        *("--ytdl=yes", "--ytdl-format=bestaudio/best"),
        f"--script-opts-append=ytdl_hook-ytdl_path={find_ytdlp()}",
        *("--load-scripts=no", "--save-position-on-quit=no", "--shuffle=no"),
        *mpv_options(replace(settings, repeat="off")),
        *_socket_option(folder, background),
    ]
    return [*options, "--pause=yes"] if background else options

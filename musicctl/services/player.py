"""Starting a local player on a playlist file."""

from __future__ import annotations

import shutil

from ..core.config import MusicConfig
from ..errors import UsageError

PLAYERS: dict[str, list[str]] = {
    "mpv": ["mpv", "--no-video", "--playlist={file}"],
    "cliamp": ["cliamp", "{file}"],
    "vlc": ["vlc", "{file}"],
    "audacious": ["audacious", "{file}"],
}
SHUFFLE_FLAGS = {"mpv": ["--shuffle"], "vlc": ["--random"]}


def choose_player(cfg: MusicConfig, requested: str = "") -> str:
    """Requested, configured, or first installed player."""
    wanted = requested or cfg.section("play").get("player")
    if wanted:
        if wanted not in PLAYERS:
            raise UsageError(f"Unknown player {wanted!r} (known: {', '.join(PLAYERS)})")
        return str(wanted)
    for name, command in PLAYERS.items():
        if shutil.which(command[0]):
            return name
    raise UsageError(f"No supported player installed ({', '.join(PLAYERS)}).")


def player_command(player: str, file: str, shuffle: bool = False) -> list[str]:
    """Command line that plays the playlist `file`."""
    # str.replace, not str.format: playlist names may contain braces
    cmd = [part.replace("{file}", file) for part in PLAYERS[player]]
    return cmd + (SHUFFLE_FLAGS.get(player, []) if shuffle else [])

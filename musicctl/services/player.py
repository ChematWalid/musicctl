"""
Starting a local player on a playlist, and knowing which ones musicctl started.

Every started player has a folder with a `lock` it holds for as long as any of its processes lives
(see `platform/players.py`), `player.json`, mpv's control socket, and its temporary playlist.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from ..actions import Action
from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..errors import MusicctlError, UsageError
from ..platform.files import make_private_folder, remove_tree
from ..platform.ipc import address
from ..platform.players import alive, end, folders, owns, start
from ..platform.programs import find_program
from ..platform.reading import read_text
from .mpv_setup import mpv_setup, preview_setup
from .place import Place
from .player_settings import PlayerSettings

log = logging.getLogger("musicctl")

PLAYERS: dict[str, list[str]] = {
    "mpv": ["mpv", "--no-video", "--playlist={file}"],
    "cliamp": ["cliamp", "{file}"],
    "vlc": ["vlc", "{file}"],
    "audacious": ["audacious", "{file}"],
}
BACKGROUND: dict[str, list[str]] = {
    "mpv": [
        *("mpv", "--no-video", "--force-window=no", "--msg-level=all=error"),
        *("--idle=no", "--keep-open=no", "--pause=no", "--playlist={file}"),
    ],
    "cliamp": ["cliamp", "--daemon", "--auto-play", "{file}"],
    "vlc": ["vlc", "--intf", "dummy", "--extraintf", "dbus", "--play-and-exit", "{file}"],
    "audacious": ["audacious", "-9", "--headless", "--quit-after-play", "--play", "{file}"],
}
"""
Without a window or terminal; each one ends after the last track, except cliamp.

The terminal input of mpv stays on: only with that it ends in order when it gets a signal. Audacious gets an
instance of its own (-9): without it, the files would go to the one the user has open.
"""


def require_installed(player: str) -> None:
    """Raises `UsageError` when the program of `player` is missing."""
    if find_program(PLAYERS[player][0]) is None:
        raise UsageError(f"{player} is not installed.", action="install_programs")


def installed_players() -> list[str]:
    """Those of `PLAYERS` that are there, the one to choose first."""
    return [name for name, command in PLAYERS.items() if find_program(command[0])]


def choose_player(cfg: MusicConfig, requested: str = "") -> str:
    """Requested, configured, or first installed player."""
    wanted = requested or cfg.section("play").get("player")
    if wanted:
        if wanted not in PLAYERS:
            raise UsageError(f"Unknown player {wanted!r} (known: {', '.join(PLAYERS)})")
        return str(wanted)
    if installed := installed_players():
        return installed[0]
    raise UsageError("No player is installed. Install mpv to play music here.", action="install_programs")


def way_to_mpv() -> Action:
    """What leads to mpv, for a message about what only mpv can do: another player may be chosen."""
    return "edit_settings" if find_program("mpv") else "install_programs"


def player_command(player: str, file: str, position: int = 1, background: bool = False) -> list[str]:
    """
    Command line that plays the playlist `file`; of the players, only mpv can begin at `position`.

    Not with `str.format`: names of playlists may contain braces.
    """
    cmd = [part.replace("{file}", file) for part in (BACKGROUND if background else PLAYERS)[player]]
    return cmd + ([f"--playlist-start={position - 1}"] if player == "mpv" and position > 1 else [])


PLAYLIST = "Selection.m3u8"
STREAM = "ytdl://"
"""Before a link: mpv asks yt-dlp at once, without trying the page itself."""
STOP_SECONDS = 5.0


@dataclass(frozen=True)
class Started:
    """A running player that musicctl started.

    Attributes:
        pid: The player; in the background, the leader of the session it runs in.
        folder: Its files, removed when it ends.
        preview: It streams songs that are not in the library, beside the list that waits.
    """

    player: str
    pid: int
    background: bool
    folder: Path
    preview: bool = False

    @property
    def socket(self) -> Path:
        """Where mpv's JSON IPC waits."""
        return address(self.folder)

    @property
    def alive(self) -> bool:
        """Whether any of its processes still runs."""
        return alive(self.folder)

    def owns(self, pid: int) -> bool:
        """Whether process `pid` belongs to it."""
        return owns(self.folder, self.pid, self.background, pid)

    def kill(self) -> None:
        """End it at once."""
        end(self.folder, self.pid, self.background, force=True)

    def terminate(self) -> None:
        """End it, by force after a while. Raises `MusicctlError` when it survives."""
        for force in (False, True):
            deadline = time.monotonic() + STOP_SECONDS
            if self.alive:
                end(self.folder, self.pid, self.background, force)
            while self.alive and time.monotonic() < deadline:
                time.sleep(0.02)
        if self.alive:
            raise MusicctlError(f"{self.player} (process {self.pid}) does not end.")
        remove_tree(self.folder, ignore_errors=True)


def _players_dir(cfg: MusicConfig) -> Path:
    """Directory only this user can enter: whoever reaches mpv's socket can run programs."""
    path = folders(cfg.state_dir)
    for folder in path:
        if not make_private_folder(folder):
            raise MusicctlError(f"{folder} belongs to another user.")
    return path[-1].absolute()


def started_players(cfg: MusicConfig, every_library: bool = False) -> list[Started]:
    """
    Players musicctl started for this library (or, in the same runtime folder, any) that still run, newest first.

    One that ends meanwhile is left out. The folder of one that was killed, together with whatever should have
    cleaned up, is deleted.
    """
    own = _players_dir(cfg)
    found = []
    for file in own.parent.glob("*/*/player.json") if every_library else own.glob("*/player.json"):
        try:
            player = Started(**json.loads(read_text(file)), folder=file.parent)
            since = file.stat().st_mtime_ns
        except FileNotFoundError:
            continue
        except (ValueError, TypeError) as exc:
            log.warning("Ignoring %s: %s", file, exc)
            continue
        if player.alive:
            found.append((since, player))
        else:
            remove_tree(player.folder, ignore_errors=True)
    return [player for _since, player in sorted(found, key=lambda x: x[0], reverse=True)]


def last_controlled(cfg: MusicConfig) -> str:
    """Name of the player that got the last command ("" when none did)."""
    try:
        return read_text(_players_dir(cfg) / "last")
    except FileNotFoundError:
        return ""


def remember_controlled(cfg: MusicConfig, name: str) -> None:
    """So that of two paused players, `toggle` resumes the one it paused."""
    atomic_write_text(_players_dir(cfg) / "last", name)


def spawn(
    cfg: MusicConfig,
    player: str,
    place: Place,
    settings: PlayerSettings,
    output: IO[bytes] | None = None,
    preview: bool = False,
) -> tuple[subprocess.Popen[bytes], Started]:
    """
    Start `player`. Its playlist is a temporary file that lives as long as the player.

    Args:
        place: What to play. Only mpv begins at its second.
        settings: What only mpv takes when it starts.
        output: Runs it in the background, in its own session, and receives what it prints.
        preview: The songs are links. In the background, mpv then loads the first one and waits.

    Raises:
        UsageError: If it is not installed.
    """
    require_installed(player)
    background = output is not None
    folder = Path(tempfile.mkdtemp(dir=_players_dir(cfg)))
    try:
        file = folder / PLAYLIST
        file.write_text(place.text(1 if player == "mpv" else place.position), encoding="utf-8")
        command = player_command(player, str(file), place.position, background)
        environment = dict(os.environ)
        if preview:
            command += preview_setup(cfg, folder, settings, background)
        elif player == "mpv":
            options, more = mpv_setup(cfg, folder, place, settings, background)
            command += options
            environment |= more
        proc = start(command, environment, folder, output)
    except BaseException:
        remove_tree(folder, ignore_errors=True)
        raise
    started = Started(player, proc.pid, background, folder, preview)
    record = {"player": player, "pid": proc.pid, "background": background, "preview": preview}
    try:
        atomic_write_text(folder / "player.json", json.dumps(record))
    except BaseException:
        started.terminate()
        raise
    return proc, started

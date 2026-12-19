"""
Starting a local player on a playlist, and knowing which ones musicctl started.

Every started player has a folder with a `lock` it holds (as an inherited file descriptor) for as
long as any of its processes lives, `player.json`, mpv's control socket, and temporary playlists.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..errors import MusicctlError, UsageError

log = logging.getLogger("musicctl")

PLAYERS: dict[str, list[str]] = {
    "mpv": ["mpv", "--no-video", "--playlist={file}"],
    "cliamp": ["cliamp", "{file}"],
    "vlc": ["vlc", "{file}"],
    "audacious": ["audacious", "{file}"],
}
# Without a window or terminal; each one ends after the last track, except cliamp. Audacious gets an
# instance of its own (-9): without it, the files would go to the one the user has open.
BACKGROUND: dict[str, list[str]] = {
    "mpv": [
        *("mpv", "--no-video", "--force-window=no", "--input-terminal=no", "--msg-level=all=error"),
        *("--idle=no", "--keep-open=no", "--pause=no", "--playlist={file}"),
    ],
    "cliamp": ["cliamp", "--daemon", "--auto-play", "{file}"],
    "vlc": ["vlc", "--intf", "dummy", "--extraintf", "dbus", "--play-and-exit", "{file}"],
    "audacious": ["audacious", "-9", "--headless", "--quit-after-play", "--play", "{file}"],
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


def player_command(player: str, file: str, shuffle: bool = False, background: bool = False) -> list[str]:
    """Command line that plays the playlist `file`."""
    # str.replace, not str.format: playlist names may contain braces
    cmd = [part.replace("{file}", file) for part in (BACKGROUND if background else PLAYERS)[player]]
    return cmd + (SHUFFLE_FLAGS.get(player, []) if shuffle else [])


MAX_SOCKET_PATH = 107  # Linux limit
STOP_SECONDS = 5.0
# Removes the player's folder however the player ends. The trap lets it outlive a signal to the group.
SUPERVISOR = 'trap : TERM INT; "$@"; code=$?; /bin/rm -rf -- "$0"; exit $code'


@dataclass(frozen=True)
class Started:
    """A running player that musicctl started.

    Attributes:
        pid: The player; in the background, the leader of the session it runs in.
        folder: Its files, removed when it ends.
    """

    player: str
    pid: int
    background: bool
    folder: Path

    @property
    def socket(self) -> Path:
        """mpv's JSON IPC socket."""
        return self.folder / "mpv.sock"

    @property
    def alive(self) -> bool:
        """Whether any of its processes still runs."""
        try:
            with (self.folder / "lock").open() as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except FileNotFoundError:
            pass
        return False

    def owns(self, pid: int) -> bool:
        """Whether process `pid` belongs to it."""
        try:
            return pid == self.pid or (self.background and os.getsid(pid) == self.pid)
        except ProcessLookupError:
            return False

    def terminate(self) -> None:
        """End it, by force after a while. Raises `MusicctlError` when it survives."""
        kill = os.killpg if self.background else os.kill
        for number in (signal.SIGTERM, signal.SIGKILL):
            deadline = time.monotonic() + STOP_SECONDS
            if self.alive:
                with suppress(ProcessLookupError):
                    kill(self.pid, number)
            while self.alive and time.monotonic() < deadline:
                time.sleep(0.02)
        if self.alive:
            raise MusicctlError(f"{self.player} (process {self.pid}) does not end.")
        shutil.rmtree(self.folder, ignore_errors=True)


def _players_dir(cfg: MusicConfig) -> Path:
    """Directory only this user can enter: whoever reaches mpv's socket can run programs."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime and Path(runtime).is_dir():
        library = hashlib.sha256(str(cfg.state_dir.absolute()).encode()).hexdigest()[:8]
        folders = [Path(runtime) / "musicctl", Path(runtime) / "musicctl" / library]
    else:
        folders = [cfg.state_dir / "players"]
    for folder in folders:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink() or folder.stat().st_uid != os.geteuid():
            raise MusicctlError(f"{folder} belongs to another user.")
        folder.chmod(0o700)
    return folders[-1].absolute()


def started_players(cfg: MusicConfig) -> list[Started]:
    """Players musicctl started for this library that still run, newest first."""
    found = []
    for file in _players_dir(cfg).glob("*/player.json"):
        try:
            player = Started(**json.loads(file.read_text(encoding="utf-8")), folder=file.parent)
            since = file.stat().st_mtime_ns
        except FileNotFoundError:  # it has just ended
            continue
        except (ValueError, TypeError) as exc:
            log.warning("Ignoring %s: %s", file, exc)
            continue
        if player.alive:
            found.append((since, player))
        else:  # killed together with whatever should have cleaned up
            shutil.rmtree(player.folder, ignore_errors=True)
    return [player for _since, player in sorted(found, key=lambda x: x[0], reverse=True)]


def last_controlled(cfg: MusicConfig) -> str:
    """Name of the player that got the last command ("" when none did)."""
    try:
        return (_players_dir(cfg) / "last").read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def remember_controlled(cfg: MusicConfig, name: str) -> None:
    """So that of two paused players, `toggle` resumes the one it paused."""
    atomic_write_text(_players_dir(cfg) / "last", name)


def spawn(
    cfg: MusicConfig,
    player: str,
    playlist: Path | str,
    shuffle: bool = False,
    output: IO[bytes] | None = None,
) -> tuple[subprocess.Popen[bytes], Started]:
    """
    Start `player`.

    Args:
        playlist: A playlist file, or the text of a temporary one that lives as long as the player.
        output: Runs it in the background, in its own session, and receives what it prints.

    Raises:
        UsageError: If it is not installed.
    """
    if shutil.which(PLAYERS[player][0]) is None:
        raise UsageError(f"{player} is not installed.")
    background = output is not None
    folder = Path(tempfile.mkdtemp(dir=_players_dir(cfg)))
    try:
        if isinstance(playlist, str):
            file = folder / "Selection.m3u8"
            file.write_text(playlist, encoding="utf-8")
        else:
            file = playlist.absolute()
        command = player_command(player, str(file), shuffle, background)
        socket = folder / "mpv.sock"
        if player == "mpv" and len(os.fsencode(socket)) <= MAX_SOCKET_PATH:
            command.append(f"--input-ipc-server={socket}")
        elif player == "mpv" and background:
            raise MusicctlError(
                f"The path of mpv's control socket is too long ({socket}): set XDG_RUNTIME_DIR."
            )
        with (folder / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if background:
                proc = subprocess.Popen(
                    ["/bin/sh", "-c", SUPERVISOR, str(folder), *command],
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=output,
                    pass_fds=[lock.fileno()],
                    start_new_session=True,
                    cwd="/",
                )
            else:
                proc = subprocess.Popen(command, pass_fds=[lock.fileno()])
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    started = Started(player, proc.pid, background, folder)
    record = {"player": player, "pid": proc.pid, "background": background}
    try:
        atomic_write_text(folder / "player.json", json.dumps(record))
    except BaseException:
        started.terminate()
        raise
    return proc, started


def play(cfg: MusicConfig, player: str, playlist: Path | str, shuffle: bool = False) -> int:
    """Play `playlist` (see `spawn`) in this terminal; returns the player's exit code when it ends."""
    proc, started = spawn(cfg, player, playlist, shuffle)
    try:
        return proc.wait()
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    finally:
        shutil.rmtree(started.folder, ignore_errors=True)

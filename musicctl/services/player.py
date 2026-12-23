"""
Starting a local player on a playlist, and knowing which ones musicctl started.

Every started player has a folder with a `lock` it holds (as an inherited file descriptor) for as
long as any of its processes lives, `player.json`, mpv's control socket, and its temporary playlist.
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
from . import last_played
from .place import Place
from .player_settings import PlayerSettings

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
    # Its terminal input stays on: only with that it ends in order when it gets a signal.
    "mpv": [
        *("mpv", "--no-video", "--force-window=no", "--msg-level=all=error"),
        *("--idle=no", "--keep-open=no", "--pause=no", "--playlist={file}"),
    ],
    "cliamp": ["cliamp", "--daemon", "--auto-play", "{file}"],
    "vlc": ["vlc", "--intf", "dummy", "--extraintf", "dbus", "--play-and-exit", "{file}"],
    "audacious": ["audacious", "-9", "--headless", "--quit-after-play", "--play", "{file}"],
}


def require_installed(player: str) -> None:
    """Raises `UsageError` when the program of `player` is missing."""
    if shutil.which(PLAYERS[player][0]) is None:
        raise UsageError(f"{player} is not installed.")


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


def player_command(player: str, file: str, position: int = 1, background: bool = False) -> list[str]:
    """Command line that plays the playlist `file`; of the players, only mpv can begin at `position`."""
    # str.replace, not str.format: playlist names may contain braces
    cmd = [part.replace("{file}", file) for part in (BACKGROUND if background else PLAYERS)[player]]
    return cmd + ([f"--playlist-start={position - 1}"] if player == "mpv" and position > 1 else [])


def mpv_options(settings: PlayerSettings) -> list[str]:
    """What tells mpv the `settings` that were chosen."""
    options = [] if settings.volume is None else [f"--volume={settings.volume}"]
    if settings.muted is not None:
        options.append(f"--mute={'yes' if settings.muted else 'no'}")
    if settings.repeat is not None:
        options.append(f"--loop-playlist={'inf' if settings.repeat == 'all' else 'no'}")
        options.append(f"--loop-file={'inf' if settings.repeat == 'one' else 'no'}")
    return options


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


def started_players(cfg: MusicConfig, every_library: bool = False) -> list[Started]:
    """Players musicctl started for this library (or, in the same runtime folder, any) that still run, newest first."""
    own = _players_dir(cfg)
    found = []
    for file in own.parent.glob("*/*/player.json") if every_library else own.glob("*/player.json"):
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


def _mpv_setup(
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
    socket = folder / "mpv.sock"
    if len(os.fsencode(socket)) <= MAX_SOCKET_PATH:
        options.append(f"--input-ipc-server={socket}")
    elif background:
        raise MusicctlError(f"The path of mpv's control socket is too long ({socket}): set XDG_RUNTIME_DIR.")
    return options, environment


def _run(
    command: list[str], environment: dict[str, str], folder: Path, output: IO[bytes] | None
) -> subprocess.Popen[bytes]:
    """Start `command` with the lock of `folder`; with `output` in the background."""
    with (folder / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if output is None:
            return subprocess.Popen(command, pass_fds=[lock.fileno()], env=environment)
        return subprocess.Popen(
            ["/bin/sh", "-c", SUPERVISOR, str(folder), *command],
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=output,
            pass_fds=[lock.fileno()],
            start_new_session=True,
            cwd="/",
            env=environment,
        )


def spawn(
    cfg: MusicConfig,
    player: str,
    place: Place,
    settings: PlayerSettings,
    output: IO[bytes] | None = None,
) -> tuple[subprocess.Popen[bytes], Started]:
    """
    Start `player`. Its playlist is a temporary file that lives as long as the player.

    Args:
        place: What to play. Only mpv begins at its second.
        settings: What only mpv takes when it starts.
        output: Runs it in the background, in its own session, and receives what it prints.

    Raises:
        UsageError: If it is not installed.
    """
    require_installed(player)
    background = output is not None
    folder = Path(tempfile.mkdtemp(dir=_players_dir(cfg)))
    try:
        file = folder / "Selection.m3u8"
        file.write_text(place.text(1 if player == "mpv" else place.position), encoding="utf-8")
        command = player_command(player, str(file), place.position, background)
        environment = dict(os.environ)
        if player == "mpv":
            options, more = _mpv_setup(cfg, folder, place, settings, background)
            command += options
            environment |= more
        proc = _run(command, environment, folder, output)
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

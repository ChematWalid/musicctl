"""YouTube Music account access: login, reading playlists, and what is known of them. `ytm_push` changes them."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.jobs import run as run_process
from ..core.lock import brief_lock
from ..download.spotdl_env import run_json_helper, spotdl_python
from ..errors import MusicctlError
from ..helpers import HELPERS_DIR
from ..lyrics.cache import MissCache
from ..platform import folders
from ..platform.files import remove
from ..platform.programs import CLIPBOARD, find_program
from ..platform.reading import read_json_if_there
from ..remotes import RemoteItem, RemotePlaylist
from ..sync.index import load_index

log = logging.getLogger("musicctl")

DEFAULT_AUTH_FILE = f"{folders.CONFIG}/ytmusic_auth.json"
SOURCE_PREFIX = "ytm:"
PRIVACY_CHOICES = ("PRIVATE", "UNLISTED", "PUBLIC")
"""Who can see a playlist that is new there; the first one when nothing is set."""


def auth_file(cfg: MusicConfig) -> Path:
    """`[ytmusic] auth_file` (default `~/.config/musicctl/ytmusic_auth.json`)."""
    return Path(str(cfg.section("ytmusic").get("auth_file", DEFAULT_AUTH_FILE))).expanduser()


def require_auth(cfg: MusicConfig) -> Path:
    """Auth file path; raises with instructions when missing."""
    path = auth_file(cfg)
    if not path.is_file():
        raise MusicctlError(
            f"You are not logged in to YouTube Music: there is no {path}.", action="login_ytmusic"
        )
    return path


def clipboard_text() -> str:
    """Current clipboard contents."""
    readers = [[found, *cmd[1:]] for cmd in CLIPBOARD if (found := find_program(cmd[0]))]
    for cmd in readers:
        proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout
    if readers:
        raise MusicctlError("The clipboard is empty.")
    raise MusicctlError(f"Reading the clipboard needs {' or '.join(cmd[0] for cmd in CLIPBOARD)}.")


def run_auth(cfg: MusicConfig, headers_file: Path | None = None, from_clipboard: bool = False) -> int:
    """
    Browser-headers login. Headers come from `headers_file`, the clipboard, or (default)
    an interactive paste on stdin. Returns the helper's exit code.
    """
    path = auth_file(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [spotdl_python(), str(HELPERS_DIR / "ytm_auth.py"), str(path)]
    if from_clipboard:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tmp:
            os.chmod(tmp.name, 0o600)
            tmp.write(clipboard_text())
        try:
            return subprocess.run([*cmd, tmp.name], check=False).returncode
        finally:
            remove(Path(tmp.name), missing_ok=True)
    if headers_file is not None:
        return subprocess.run([*cmd, str(headers_file.expanduser())], check=False).returncode
    return subprocess.run(cmd, check=False).returncode


def finish_auth(cfg: MusicConfig, headers: str) -> None:
    """Save a login from the text of copied request headers."""
    path = auth_file(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [spotdl_python(), str(HELPERS_DIR / "ytm_auth.py"), str(path)]
    proc = run_process(cmd, input=headers, capture_output=True)
    if proc.returncode != 0:
        raise MusicctlError((proc.stderr.strip().splitlines() or ["YouTube Music login failed"])[-1])


def check_auth(cfg: MusicConfig) -> dict[str, Any]:
    """Ask YouTube Music whose login is saved: `{"account"}`, or `{"refused": reason}`."""
    answer: dict[str, Any] = run_json_helper(
        HELPERS_DIR / "ytm_account.py",
        str(auth_file(cfg)),
        what="Checking the YouTube Music login",
        attempts=1,
    )
    return answer


PARTS = ("playlists", "videos", "origins")


class PushState:
    """
    `ytmusic_push.json`: what is known of playlists and songs on YouTube Music.

    A push takes minutes and another may run meanwhile, so `save` writes only what was changed here.

    Attributes:
        playlists: Playlist name -> its id there.
        videos: Local file -> the video that it is there.
        origins: Local file -> `[video id, "sync" or "search"]`, for videos that a pull brought or a search
            whose results were checked. One without this is from an older version, which took any result.
        gone: Ids of videos that YouTube did not take. They count for a while only: its answer does not tell a
            video that was deleted from a fault that passes.
    """

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "ytmusic_push.json"
        self._take(self._stored())
        self.gone = MissCache(state_dir, "ytmusic_gone")

    def _stored(self) -> dict[str, dict[str, Any]]:
        try:
            data = read_json_if_there(self.path, {})
        except ValueError as exc:
            log.warning("Rebuilding unreadable %s: %s", self.path, exc)
            data = {}
        return {name: dict(data.get(name, {})) for name in PARTS}

    def _take(self, data: dict[str, dict[str, Any]]) -> None:
        self._before = {name: dict(data[name]) for name in PARTS}
        self.playlists: dict[str, str] = data["playlists"]
        self.videos: dict[str, str] = data["videos"]
        self.origins: dict[str, list[str]] = data["origins"]

    def known(self, file: str, origin: str) -> str:
        """The video of `file` if it is known from `origin`, else ""."""
        video_id = self.videos.get(file, "")
        return video_id if self.origins.get(file) == [video_id, origin] else ""

    def note(self, file: str, video_id: str | None, origin: str) -> None:
        """Remember the video of `file` (None: what was known is wrong)."""
        self.origins.pop(file, None)
        if video_id is None:
            self.videos.pop(file, None)
            return
        self.videos[file] = video_id
        if origin in ("sync", "search"):
            self.origins[file] = [video_id, origin]

    def save(self) -> None:
        """Persist what was changed here, together with what other programs saved meanwhile."""
        with brief_lock(self.path.with_suffix(".lock")):
            data = self._stored()
            for name, stored in data.items():
                before, now = self._before[name], getattr(self, name)
                for key in before.keys() - now.keys():
                    stored.pop(key, None)
                stored.update({key: value for key, value in now.items() if before.get(key) != value})
            atomic_write_text(self.path, json.dumps(data, indent=2, ensure_ascii=False))
        self._take(data)


def synced_video_ids(cfg: MusicConfig) -> dict[str, str]:
    """Filename -> video id of the tracks synced from YouTube Music."""
    return {
        fname: key[len(SOURCE_PREFIX) :]
        for key, fname in load_index(cfg.state_dir).items()
        if key.startswith(SOURCE_PREFIX)
    }


def known_video_ids(cfg: MusicConfig, state: PushState) -> dict[str, str]:
    """Filename -> video id from earlier pushes and from tracks synced from YouTube Music."""
    return {**synced_video_ids(cfg), **state.videos}


def remote_playlist(data: dict[str, Any]) -> RemotePlaylist:
    """Convert the output of `ytm_read.read_playlist`."""
    items = [
        RemoteItem(
            t["id"],
            t["title"],
            ", ".join(t["artists"]),
            t["duration"],
            f"https://music.youtube.com/watch?v={t['id']}" if t["id"] else "",
        )
        for t in data["tracks"]
    ]
    return RemotePlaylist(data["id"], items, data["hidden"])


def read_playlist(cfg: MusicConfig, name: str, playlist_id: str = "") -> RemotePlaylist:
    """
    Every track of a playlist: `playlist_id` (a public one needs no login), else your own playlist `name`.

    Raises:
        MusicctlError: If it does not exist, or YouTube did not send all of it.
    """
    auth = auth_file(cfg) if playlist_id and not auth_file(cfg).is_file() else require_auth(cfg)
    data = run_json_helper(
        HELPERS_DIR / "ytm_read.py",
        str(auth) if auth.is_file() else "",
        playlist_id,
        name,
        what=f"Reading '{name}' from YouTube Music",
    )
    return remote_playlist(data)

"""YouTube Music account access: login, reading playlists, and what is known of them. `ytm_push` changes them."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.lock import brief_lock
from ..download.spotdl_env import run_json_helper
from ..errors import MusicctlError
from ..helpers import HELPERS_DIR
from ..lyrics.cache import MissCache
from ..platform import folders
from ..platform.files import remove, replace
from ..platform.programs import CLIPBOARD, find_program
from ..platform.reading import read_json_if_there, read_text
from ..remotes import RemoteItem, RemotePlaylist
from ..sync.index import load_index
from .ytm_login import AGAIN, login_headers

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


def run_auth(cfg: MusicConfig, headers_file: Path | None = None, from_clipboard: bool = False) -> None:
    """Log in with request headers from `headers_file`, the clipboard, or (default) a paste on stdin."""
    if from_clipboard:
        headers = clipboard_text()
    elif headers_file is not None:
        headers = read_text(headers_file.expanduser())
    else:
        print(f"{AGAIN} Paste them, then press Enter and Ctrl-D.", file=sys.stderr)
        headers = sys.stdin.read()
    finish_auth(cfg, headers)


def finish_auth(cfg: MusicConfig, headers: str) -> dict[str, Any]:
    """
    Save the login that is in copied request `headers`, unless YouTube Music refuses it.

    Returns what `check_auth` says of it; without an answer, `{}`: it is saved, and nobody has confirmed it.
    """
    path, answer = auth_file(cfg), {}
    pending = path.with_name(f".{path.name}.new")
    atomic_write_text(pending, json.dumps(login_headers(headers), indent=4), mode=0o600)
    try:
        try:
            answer = _whose(pending)
        except MusicctlError as exc:
            log.warning("The login is saved, but not confirmed: %s", exc)
        if refused := answer.get("refused"):
            raise MusicctlError(f"{refused} {AGAIN}", action="login_ytmusic")
        replace(pending, path)
    finally:
        remove(pending, missing_ok=True)
    return answer


def check_auth(cfg: MusicConfig) -> dict[str, Any]:
    """Ask YouTube Music whose login is saved: `{"account"}`, or `{"refused": reason}`."""
    path = auth_file(cfg)
    try:
        _repair(path)
    except MusicctlError:
        return {"refused": "The saved login is damaged."}
    return _whose(path)


def _repair(path: Path) -> None:
    """Version 0.1.0 also saved headers that YouTube does not take."""
    saved = read_json_if_there(path, {})
    text = "\n".join(f"{name}: {value}" for name, value in saved.items())
    if any("." in name or "/" in name for name in saved):
        atomic_write_text(path, json.dumps(login_headers(text), indent=4), mode=0o600)


def _whose(login: Path) -> dict[str, Any]:
    script, what = HELPERS_DIR / "ytm_account.py", "Checking the login to YouTube Music"
    answer: dict[str, Any] = run_json_helper(script, str(login), what=what, attempts=1)
    return answer


def _refusal(cfg: MusicConfig) -> str:
    """Why YouTube Music does not accept the saved login ("": it does, or does not say)."""
    try:
        return str(check_auth(cfg).get("refused", ""))
    except MusicctlError as exc:
        log.debug("The login could not be checked: %s", exc)
        return ""


@contextmanager
def login_in_use(cfg: MusicConfig) -> Iterator[None]:
    """
    When what is done with the saved login fails, YouTube Music is asked whether the login has ended.

    Raises:
        MusicctlError: That it has, with the login as the way out. Without a sure answer, the error as it was.
    """
    try:
        yield
    except MusicctlError as exc:
        if not exc.action and auth_file(cfg).is_file() and (refused := _refusal(cfg)):
            raise MusicctlError(refused, action="login_ytmusic") from exc
        raise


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
    with login_in_use(cfg):
        data = run_json_helper(
            HELPERS_DIR / "ytm_read.py",
            str(auth) if auth.is_file() else "",
            playlist_id,
            name,
            what=f"Reading '{name}' from YouTube Music",
        )
    return remote_playlist(data)

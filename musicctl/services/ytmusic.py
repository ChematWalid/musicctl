"""YouTube Music account access: login, pushing local playlists (seen by Metrolist etc.), reading them back."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.jobs import run as run_process
from ..core.models import PlaylistEntry
from ..core.progress import StepProgress
from ..download.spotdl_env import run_json_helper, spotdl_python
from ..errors import MusicctlError
from ..helpers import HELPERS_DIR
from ..platform import folders
from ..platform.files import remove
from ..platform.reading import read_if_there
from ..remotes import RemoteItem, RemotePlaylist, load_base, push_finished, push_started
from ..sync.index import load_index

log = logging.getLogger("musicctl")

DEFAULT_AUTH_FILE = f"{folders.CONFIG}/ytmusic_auth.json"
SOURCE_PREFIX = "ytm:"
PRIVACY_CHOICES = ("PRIVATE", "UNLISTED", "PUBLIC")


def auth_file(cfg: MusicConfig) -> Path:
    """`[ytmusic] auth_file` (default `~/.config/musicctl/ytmusic_auth.json`)."""
    return Path(str(cfg.section("ytmusic").get("auth_file", DEFAULT_AUTH_FILE))).expanduser()


def require_auth(cfg: MusicConfig) -> Path:
    """Auth file path; raises with instructions when missing."""
    path = auth_file(cfg)
    if not path.is_file():
        raise MusicctlError(
            f"YouTube Music is not authenticated: run `musicctl auth ytmusic` (expects {path})."
        )
    return path


def clipboard_text() -> str:
    """Current clipboard contents (Wayland `wl-paste`, else X11 `xclip`)."""
    for cmd in (["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"]):
        if shutil.which(cmd[0]):
            proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
    raise MusicctlError("Clipboard is empty or no clipboard tool (wl-paste/xclip) is installed.")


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


class PushState:
    """`ytmusic_push.json`: playlist name -> YT playlist id, local filename -> video id."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "ytmusic_push.json"
        data: dict[str, dict[str, str]] = {}
        if (text := read_if_there(self.path)) is not None:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                log.warning("Rebuilding unreadable %s: %s", self.path, exc)
        self.playlists: dict[str, str] = dict(data.get("playlists", {}))
        self.videos: dict[str, str] = dict(data.get("videos", {}))

    def save(self) -> None:
        """Persist the state."""
        atomic_write_text(
            self.path,
            json.dumps({"playlists": self.playlists, "videos": self.videos}, indent=2, ensure_ascii=False),
        )


def known_video_ids(cfg: MusicConfig, state: PushState) -> dict[str, str]:
    """Filename -> video id from earlier pushes and from tracks synced from YouTube Music."""
    from_sync = {
        fname: key[len(SOURCE_PREFIX) :]
        for key, fname in load_index(cfg.state_dir).items()
        if key.startswith(SOURCE_PREFIX)
    }
    return {**from_sync, **state.videos}


def _remote_playlist(data: dict[str, Any]) -> RemotePlaylist:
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
    return _remote_playlist(data)


def push_playlist(
    cfg: MusicConfig,
    name: str,
    entries: list[PlaylistEntry],
    privacy: str = "PRIVATE",
    progress: StepProgress | None = None,
) -> tuple[int, int]:
    """
    Create or replace the YouTube Music playlist `name` with `entries`' tracks.

    Tracks without a known video id are searched by label. Returns `(pushed, not_found)`.
    """
    auth = require_auth(cfg)
    state = PushState(cfg.state_dir)
    known = known_video_ids(cfg, state)
    payload = {
        "name": name,
        # A playlist that was only pulled so far is updated too, not duplicated.
        "playlist_id": state.playlists.get(name) or load_base(cfg.state_dir, "ytmusic", name).id or None,
        "privacy": privacy,
        "tracks": [{"label": e.label, "video_id": known.get(e.filename)} for e in entries],
    }
    push_started(cfg.state_dir, "ytmusic", name)
    with tempfile.TemporaryDirectory(prefix="musicctl-push-") as tmp:
        payload_file = Path(tmp) / "payload.json"  # a command-line argument is limited to 128 KB
        payload_file.write_text(json.dumps(payload), encoding="utf-8")
        result = run_json_helper(
            HELPERS_DIR / "ytm_push.py",
            str(auth),
            str(payload_file),
            what=f"Pushing '{name}' to YouTube Music",
            progress=progress,
        )
    state.playlists[name] = str(result["playlist_id"])
    for entry, vid in zip(entries, result["video_ids"], strict=True):
        if vid:
            state.videos[entry.filename] = str(vid)
    state.save()
    if remote := result.get("remote"):  # absent when it could not be read back
        ids = {e.filename: str(vid) for e, vid in zip(entries, result["video_ids"], strict=True) if vid}
        push_finished(cfg.state_dir, "ytmusic", name, ids, lambda: _remote_playlist(remote))
    not_found = sum(1 for vid in result["video_ids"] if not vid)
    return len(entries) - not_found, not_found

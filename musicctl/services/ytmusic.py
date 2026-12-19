"""YouTube Music account access: authentication and pushing local playlists (seen by Metrolist etc.)."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.models import PlaylistEntry
from ..core.progress import StepProgress
from ..download.spotdl_env import run_json_helper, spotdl_python
from ..errors import MusicctlError
from ..helpers import HELPERS_DIR
from ..sync.index import load_index

log = logging.getLogger("musicctl")

DEFAULT_AUTH_FILE = "~/.config/musicctl/ytmusic_auth.json"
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
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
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
            Path(tmp.name).unlink(missing_ok=True)
    if headers_file is not None:
        return subprocess.run([*cmd, str(headers_file.expanduser())], check=False).returncode
    return subprocess.run(cmd, check=False).returncode


class PushState:
    """`ytmusic_push.json`: playlist name -> YT playlist id, local filename -> video id."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "ytmusic_push.json"
        data: dict[str, dict[str, str]] = {}
        if self.path.is_file():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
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
        "playlist_id": state.playlists.get(name),
        "privacy": privacy,
        "tracks": [{"label": e.label, "video_id": known.get(e.filename)} for e in entries],
    }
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
    not_found = sum(1 for vid in result["video_ids"] if not vid)
    return len(entries) - not_found, not_found

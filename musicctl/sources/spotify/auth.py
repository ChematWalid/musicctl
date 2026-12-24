"""Spotify OAuth through spotDL (needed only for private playlists / liked songs)."""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any

from ...core import jobs
from ...core.config import MusicConfig
from ...download.spotdl_env import spotdl_python
from ...errors import MusicctlError
from ...helpers import HELPERS_DIR
from .spotdl_cli import credentials

log = logging.getLogger("musicctl")


def run_auth(spotdl_bin: str, cfg: MusicConfig) -> int:
    """Launch spotDL's login flow; the token is cached by spotDL. Returns spotDL's exit code."""
    client_id, client_secret = credentials(cfg)
    with tempfile.TemporaryDirectory(prefix="musicctl-auth-") as tmp:
        cmd = [spotdl_bin, "save", "saved", "--save-file", str(Path(tmp) / "auth_test.spotdl"), "--user-auth"]
        if client_id:
            cmd += ["--client-id", client_id]
        if client_secret:
            cmd += ["--client-secret", client_secret]
        log.info("Launching spotDL interactive Spotify authentication...")
        result = jobs.run(cmd)
    if result.returncode == 0:
        log.info("Authentication successful and cached for future syncs.")
    else:
        log.error("Authentication exited with code %d.", result.returncode)
    return result.returncode


def start_auth(cfg: MusicConfig) -> str:
    """Step 1 of a login without a terminal: the URL to open."""
    return str(_helper(cfg, reply=""))


def finish_auth(cfg: MusicConfig, reply: str) -> None:
    """Step 2: `reply` is the address the browser was sent to after approving; saves spotDL's token."""
    if "code=" not in reply:
        raise MusicctlError("Expected the whole address the browser was sent to; it contains `code=`.")
    _helper(cfg, reply=reply)


def token_file() -> Path:
    """Where spotDL keeps the token (the rule of its `get_spotdl_path`)."""
    old, new = Path("~/.spotdl").expanduser(), Path("~/.config/spotdl").expanduser()
    return (old if old.exists() and not new.exists() else new) / ".spotipy"


def check_auth(cfg: MusicConfig) -> dict[str, Any]:
    """Ask Spotify whose token is saved: `{"account"}`, or `{"refused": reason}`."""
    answer: dict[str, Any] = _helper(cfg, reply="", check=True)
    return answer


def _helper(cfg: MusicConfig, **request: Any) -> Any:
    """The secrets go to stdin: other users can read command lines."""
    client_id, client_secret = credentials(cfg)
    given = {"client_id": client_id, "client_secret": client_secret, **request}
    cmd = [spotdl_python(), str(HELPERS_DIR / "spotify_auth.py")]
    proc = jobs.run(cmd, input=json.dumps(given), capture_output=True)
    if proc.returncode != 0:
        raise MusicctlError(
            f"Spotify login failed: {(proc.stderr.strip().splitlines() or ['no output'])[-1]}"
        )
    return json.loads(proc.stdout)

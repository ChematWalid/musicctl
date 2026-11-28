"""Interactive Spotify OAuth through spotDL (needed only for private playlists / liked songs)."""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path

from ...core.config import MusicConfig

log = logging.getLogger("musicctl")


def run_auth(spotdl_bin: str, cfg: MusicConfig) -> int:
    """Launch spotDL's login flow; the token is cached by spotDL. Returns spotDL's exit code."""
    sp = cfg.section("spotify")
    with tempfile.TemporaryDirectory(prefix="musicctl-auth-") as tmp:
        cmd = [spotdl_bin, "save", "saved", "--save-file", str(Path(tmp) / "auth_test.spotdl"), "--user-auth"]
        if sp.get("client_id"):
            cmd += ["--client-id", str(sp["client_id"])]
        if sp.get("client_secret"):
            cmd += ["--client-secret", str(sp["client_secret"])]
        log.info("Launching spotDL interactive Spotify authentication...")
        result = subprocess.run(cmd, check=False)
    if result.returncode == 0:
        log.info("Authentication successful and cached for future syncs.")
    else:
        log.error("Authentication exited with code %d.", result.returncode)
    return result.returncode

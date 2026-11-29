"""Installing the cliamp "Lyrics" visualizer plugin shipped with musicctl."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ..errors import MusicctlError

PLUGIN_SOURCE = Path(__file__).with_name("cliamp_lyrics.lua")
PLUGIN_NAME = "lyrics"


def cliamp_config_dir() -> Path:
    """cliamp's config directory: $CLIAMP_CONFIG_DIR, $XDG_CONFIG_HOME/cliamp, or ~/.config/cliamp."""
    if os.environ.get("CLIAMP_CONFIG_DIR"):
        return Path(os.environ["CLIAMP_CONFIG_DIR"]).expanduser()
    base = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser()
    return base / "cliamp"


def install_plugin() -> Path:
    """Copy the plugin into cliamp's plugin folder and trust this exact version (explicit request = consent)."""
    target = cliamp_config_dir() / "plugins" / f"{PLUGIN_NAME}.lua"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PLUGIN_SOURCE, target)
    if shutil.which("cliamp") is None:
        raise MusicctlError(f"Copied to {target}, but cliamp is not installed to trust it.")
    proc = subprocess.run(
        ["cliamp", "plugins", "trust", PLUGIN_NAME, "--yes"], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise MusicctlError(
            f"Copied to {target}, but `cliamp plugins trust {PLUGIN_NAME}` failed: {proc.stderr.strip()}"
        )
    return target

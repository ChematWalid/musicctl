"""Installing the cliamp "Lyrics" visualizer plugin shipped with musicctl."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ..errors import MusicctlError

PLUGIN_SOURCE = Path(__file__).with_name("wasm") / "lyrics.wasm"
PLUGIN_NAME = "lyrics"


def cliamp_config_dir() -> Path:
    """cliamp's config directory: $CLIAMP_CONFIG_DIR, $XDG_CONFIG_HOME/cliamp, or ~/.config/cliamp."""
    if os.environ.get("CLIAMP_CONFIG_DIR"):
        return Path(os.environ["CLIAMP_CONFIG_DIR"]).expanduser()
    base = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser()
    return base / "cliamp"


def install_plugin() -> Path:
    """Install and trust the Wasm Lyrics plugin in cliamp (explicit request = consent)."""
    if shutil.which("cliamp") is None:
        raise MusicctlError("cliamp is not installed.")
    proc = subprocess.run(
        ["cliamp", "plugins", "install", "--yes", str(PLUGIN_SOURCE)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise MusicctlError(f"`cliamp plugins install` failed: {proc.stderr.strip()}")
    return cliamp_config_dir() / "plugins" / f"{PLUGIN_NAME}.wasm"

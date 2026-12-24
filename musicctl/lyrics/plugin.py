"""Installing the cliamp "Lyrics" visualizer plugin shipped with musicctl."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from ..errors import MusicctlError
from ..platform.programs import find_program

WASM_SOURCE = Path(__file__).parent / "wasm" / "lyrics.wasm"
LUA_SOURCE = Path(__file__).with_name("cliamp_lyrics.lua")
"""For cliamp 1 and 2, which know no other format."""
PLUGIN_NAME = "lyrics"


def cliamp_config_dir() -> Path:
    """cliamp's config directory: $CLIAMP_CONFIG_DIR, $XDG_CONFIG_HOME/cliamp, or ~/.config/cliamp."""
    if os.environ.get("CLIAMP_CONFIG_DIR"):
        return Path(os.environ["CLIAMP_CONFIG_DIR"]).expanduser()
    base = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser()
    return base / "cliamp"


def _run_cliamp(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([require_cliamp(), *args], capture_output=True, encoding="utf-8", check=False)


def require_cliamp() -> str:
    """Path of cliamp. Raises `MusicctlError` when it is missing. The setup does not offer it, as only some systems have it."""
    if found := find_program("cliamp"):
        return found
    raise MusicctlError("cliamp is not installed. How to get it: https://github.com/bjarneo/cliamp")


def install_plugin() -> Path:
    """
    Copy the plugin into cliamp's plugin folder and trust this exact version (explicit request = consent).

    A development build reports no such version, and is taken for a current one. Not with
    `cliamp plugins install`, which refuses to replace a plugin: nobody could ever update.
    """
    require_cliamp()
    old = re.search(r"version v?[12]\.", _run_cliamp("--version").stdout)
    source = LUA_SOURCE if old else WASM_SOURCE
    target = cliamp_config_dir() / "plugins" / f"{PLUGIN_NAME}{source.suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    proc = _run_cliamp("plugins", "trust", PLUGIN_NAME, "--yes")
    if proc.returncode != 0:
        raise MusicctlError(
            f"Copied to {target}, but `cliamp plugins trust {PLUGIN_NAME}` failed: {proc.stderr.strip()}"
        )
    return target

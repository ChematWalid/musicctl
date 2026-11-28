"""Running helper scripts inside spotDL's Python environment."""

from __future__ import annotations

import json
import logging
import subprocess
import time
from pathlib import Path
from typing import Any

from ..errors import MusicctlError
from .tools import find_bin

log = logging.getLogger("musicctl")

RETRY_DELAY_SECONDS = 3.0


def resolve_spotdl_python(spotdl_bin: str) -> str | None:
    """Interpreter of a spotdl install, read from its shebang (None if unreadable)."""
    try:
        first_line = Path(spotdl_bin).read_text(encoding="utf-8", errors="ignore").splitlines()[0]
    except (OSError, IndexError) as exc:
        log.debug("Could not read spotdl shebang from %s: %s", spotdl_bin, exc)
        return None
    if first_line.startswith("#!"):
        interp = first_line[2:].strip().split()[0]
        if Path(interp).is_file():
            return interp
    return None


def read_m3u_paths(m3u_file: Path) -> list[Path]:
    """Audio paths listed in a spotDL `--m3u` output file (empty if it was not written)."""
    if not m3u_file.is_file():
        return []
    lines = (line.strip() for line in m3u_file.read_text(encoding="utf-8").splitlines())
    return [Path(line) for line in lines if line and not line.startswith("#")]


def find_spotdl() -> str:
    """Path of the spotdl executable (PATH or ~/.local/bin)."""
    try:
        return find_bin("spotdl", (str(Path("~/.local/bin/spotdl").expanduser()),))
    except FileNotFoundError as exc:
        raise MusicctlError(
            "spotdl not found in PATH or ~/.local/bin/spotdl. Install it with: uv tool install spotdl"
        ) from exc


def spotdl_python() -> str:
    """Interpreter of the spotDL install (provides spotapi/ytmusicapi)."""
    spotdl_bin = find_spotdl()
    py_bin = resolve_spotdl_python(spotdl_bin)
    if py_bin is None:
        raise MusicctlError(
            f"Cannot find the Python interpreter of {spotdl_bin} (needed for helper scripts)."
        )
    return py_bin


def run_in_spotdl_env(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run `script` with spotDL's interpreter, capturing text output."""
    return subprocess.run([spotdl_python(), str(script), *args], capture_output=True, text=True, check=False)


def run_json_helper(script: Path, *args: str, what: str, attempts: int = 2) -> Any:
    """
    Run a helper that prints JSON on stdout and return the parsed value.

    Remote services occasionally answer with errors or truncated data, so a failed run
    or unparsable output is retried (`attempts` total) before giving up.

    Raises:
        MusicctlError: If every attempt fails; the message carries the last error.
    """
    last_error = ""
    for attempt in range(1, attempts + 1):
        proc = run_in_spotdl_env(script, *args)
        for line in proc.stderr.splitlines():
            if line.strip() and proc.returncode == 0:
                log.warning("%s: %s", what, line.strip())
        if proc.returncode == 0:
            try:
                return json.loads(proc.stdout.strip())
            except json.JSONDecodeError as exc:
                last_error = f"unparsable output ({exc}): {proc.stdout[:200]!r}"
        else:
            last_error = proc.stderr.strip()[-500:] or f"exit code {proc.returncode}"
        if attempt < attempts:
            log.warning("%s failed (attempt %d/%d): %s; retrying...", what, attempt, attempts, last_error)
            time.sleep(RETRY_DELAY_SECONDS)
    raise MusicctlError(f"{what} failed: {last_error}")

"""Running helper scripts inside spotDL's Python environment."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from ..core.jobs import Popen
from ..core.jobs import run as run_process
from ..core.progress import StepProgress
from ..errors import MusicctlError, UnreadableError
from ..platform.reading import read_text
from .tools import find_bin

log = logging.getLogger("musicctl")

RETRY_DELAY_SECONDS = 3.0


def loggable(cmd: list[str]) -> str:
    """`cmd` as one line with the Spotify client secret masked (sync.log keeps debug output)."""
    return " ".join(
        "***" if prev == "--client-secret" else arg for prev, arg in zip(["", *cmd], cmd, strict=False)
    )


def resolve_spotdl_python(spotdl_bin: str) -> str | None:
    """Interpreter of a spotdl install, read from its shebang (None if unreadable)."""
    try:
        first_line = read_text(Path(spotdl_bin), "ignore").splitlines()[0]
    except (OSError, UnreadableError, IndexError) as exc:
        log.debug("Could not read spotdl shebang from %s: %s", spotdl_bin, exc)
        return None
    if first_line.startswith("#!"):
        interp = first_line[2:].strip().split()[0]
        if Path(interp).is_file():
            return interp
    return None


def read_m3u_paths(m3u_file: Path, folder: Path) -> list[Path]:
    """Audio paths listed in the `--m3u` output file of a spotDL that ran in `folder` (none: not written)."""
    if not m3u_file.is_file():
        return []
    lines = (line.strip() for line in read_text(m3u_file).splitlines())
    return [folder / line for line in lines if line and not line.startswith("#")]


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


# Relative, for a spotDL that runs in Tracks/: it removes dots around folder names ("~/.music").
OUTPUT_TEMPLATE = "{artists} - {title}.{output-ext}"
PROGRESS_PREFIX = "__PROGRESS__ "


def run_in_spotdl_env(
    script: Path, *args: str, progress: StepProgress | None = None
) -> subprocess.CompletedProcess[str]:
    """
    Run `script` with spotDL's interpreter, capturing text output.

    With `progress`, stderr lines `__PROGRESS__ <done> <total> <detail>` are forwarded live
    (stdout goes through a temp file so a large result can never block the pipe).
    """
    cmd = [spotdl_python(), str(script), *args]
    if progress is None:
        return run_process(cmd, capture_output=True)
    with tempfile.TemporaryFile("w+", encoding="utf-8") as out:
        proc = Popen(cmd, stdout=out, stderr=subprocess.PIPE, bufsize=1)
        assert proc.stderr is not None
        errors = [line for line in proc.stderr if not _forward_progress(line, progress)]
        code = proc.wait()
        out.seek(0)
        return subprocess.CompletedProcess(cmd, code, out.read(), "".join(errors))


def _forward_progress(line: str, progress: StepProgress) -> bool:
    """Report a progress line; returns False for ordinary stderr output."""
    if not line.startswith(PROGRESS_PREFIX):
        return False
    parts = line[len(PROGRESS_PREFIX) :].rstrip("\n").split(" ", 2)
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        progress(int(parts[0]), int(parts[1]), parts[2] if len(parts) == 3 else "")
    return True


def run_json_helper(
    script: Path, *args: str, what: str, attempts: int = 2, progress: StepProgress | None = None
) -> Any:
    """
    Run a helper that prints JSON on stdout and return the parsed value.

    Remote services occasionally answer with errors or truncated data, so a failed run
    or unparsable output is retried (`attempts` total) before giving up.

    Raises:
        MusicctlError: If every attempt fails; the message carries the last error.
    """
    last_error = ""
    for attempt in range(1, attempts + 1):
        proc = run_in_spotdl_env(script, *args, progress=progress)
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

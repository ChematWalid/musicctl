"""Audio metadata probing (label + duration) via ffprobe."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger("musicctl")


def probe_audio(path: Path) -> tuple[str, int]:
    """Return `(Artist - Title label, duration_seconds)` via ffprobe."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return path.stem, 0
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            str(path),
        ],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        return path.stem, 0
    try:
        info = json.loads(proc.stdout)
        fmt = info.get("format", {})
        dur = int(float(fmt.get("duration") or 0))
        tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
        artist = tags.get("artist") or tags.get("album_artist") or ""
        title = tags.get("title") or ""
        label = f"{artist} - {title}" if artist and title else path.stem
        return label, dur
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        log.warning("ffprobe returned unreadable metadata for %s: %s", path.name, exc)
        return path.stem, 0

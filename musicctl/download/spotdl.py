"""Single-track downloads through spotDL (Spotify URLs and text searches) with byte-level progress."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from subprocess import PIPE, STDOUT

from ..core.config import MusicConfig
from ..core.jobs import Popen
from ..core.models import TrackResult
from ..helpers import HELPERS_DIR
from .probe import probe_audio
from .progress import ProgressCallback
from .reasons import reason
from .spotdl_env import OUTPUT_TEMPLATE, find_spotdl, loggable, read_m3u_paths, resolve_spotdl_python

log = logging.getLogger("musicctl")

PROGRESS_PREFIX = "__PCT__:"
AUDIO_PROVIDERS = ("youtube-music", "youtube", "soundcloud", "bandcamp", "piped")
LYRICS_PROVIDERS = ("synced", "musixmatch", "genius", "azlyrics")
"""What spotDL knows. It may learn more, so other names are passed on too."""


def spotdl_download_args(query: str, cfg: MusicConfig, m3u_path: Path) -> list[str]:
    """`spotdl download` arguments for one query, writing into `Tracks/` and listing results in `m3u_path`."""
    dl = cfg.section("download")
    args = [
        "download",
        query,
        "--output",
        OUTPUT_TEMPLATE,
        "--overwrite",
        "skip",
        "--m3u",
        str(m3u_path),
        "--simple-tui",
        "--format",
        cfg.audio_format,
        "--bitrate",
        cfg.bitrate,
    ]
    if dl.get("audio_providers"):
        args += ["--audio", *(str(p) for p in dl["audio_providers"])]
    if dl.get("lyrics_providers"):
        args += ["--lyrics", *(str(p) for p in dl["lyrics_providers"])]
    args += [str(extra) for extra in dl.get("extra_args", [])]
    return args


def stream_output(proc: Popen, on_progress: ProgressCallback | None) -> list[str]:
    """Forward `__PCT__` progress lines to `on_progress`; return the remaining output lines."""
    lines: list[str] = []
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.strip()
        if not line:
            continue
        if not line.startswith(PROGRESS_PREFIX):
            lines.append(line)
            continue
        parts = line.split(":", 2)
        if on_progress and len(parts) == 3:
            try:
                on_progress(float(parts[1]), parts[2])
            except ValueError:
                log.debug("Ignoring malformed spotdl progress line: %r", line)
    return lines


def download_via_spotdl(
    query: str,
    cfg: MusicConfig,
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
) -> TrackResult:
    """
    Download a Spotify URL or `Artist - Title` query with spotDL.

    With `on_progress`, spotDL runs under the progress-hook helper for byte-level progress.

    Raises:
        RuntimeError: If spotDL fails or reports no output file.
    """
    spotdl = find_spotdl()
    cfg.tracks_dir.mkdir(parents=True, exist_ok=True)
    if dry_run:
        return TrackResult(path=cfg.tracks_dir / f"{query}.{cfg.audio_format}", label=query, duration=0)

    with tempfile.TemporaryDirectory(prefix="musicctl-") as tmp:
        m3u_path = Path(tmp) / "out.m3u8"
        args = spotdl_download_args(query, cfg, m3u_path)
        py_bin = resolve_spotdl_python(spotdl)
        cmd = (
            [py_bin, str(HELPERS_DIR / "spotdl_progress.py"), *args]
            if py_bin and on_progress
            else [spotdl, *args]
        )
        log.debug("Running spotdl: %s", loggable(cmd))
        if on_progress:
            on_progress(5.0, "Searching with spotDL")
        proc = Popen(cmd, cfg.tracks_dir, cwd=cfg.tracks_dir, stdout=PIPE, stderr=STDOUT, bufsize=1)
        output = stream_output(proc, on_progress)
        if proc.wait() != 0:
            raise RuntimeError(f"spotDL cannot get “{query}”: {reason('\n'.join(output))}")
        paths = read_m3u_paths(m3u_path, cfg.tracks_dir)

    if not paths or not paths[0].is_file():
        raise RuntimeError(f"spotdl produced no output file for: {query}")
    label, dur = probe_audio(paths[0])
    return TrackResult(path=paths[0], label=label, duration=dur, reused=False)

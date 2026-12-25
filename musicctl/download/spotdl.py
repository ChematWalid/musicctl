"""Single-track downloads through spotDL (Spotify URLs and text searches) with byte-level progress."""

from __future__ import annotations

import logging
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from subprocess import PIPE, STDOUT

from ..core.config import MusicConfig
from ..core.downloading import bring_in, unfinished
from ..core.jobs import Popen
from ..core.models import TrackResult
from ..errors import DownloadError, MusicctlError
from ..helpers import HELPERS_DIR
from . import cookies
from .patience import YouTubeRefusesError, look_for_refusal
from .probe import probe_audio
from .progress import ProgressCallback
from .reasons import look_for_full_disk, reason
from .spotdl_env import OUTPUT_TEMPLATE, find_spotdl, loggable, read_m3u_paths, resolve_spotdl_python
from .ytdlp import ask_for

log = logging.getLogger("musicctl")

PROGRESS_PREFIX = "__PCT__:"
_FAILED_VIDEO = re.compile(r"YT-DLP download error - (https://(?:www\.|music\.)?youtube\.com/\S+)")
AUDIO_PROVIDERS = ("youtube-music", "youtube", "soundcloud", "bandcamp", "piped")
LYRICS_PROVIDERS = ("synced", "musixmatch", "genius", "azlyrics")
"""What spotDL knows. It may learn more, so other names are passed on too."""


def spotdl_download_args(query: str, cfg: MusicConfig, m3u_path: Path) -> list[str]:
    """`spotdl download` arguments for one query, writing into the folder where it runs and listing results in `m3u_path`."""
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
    args += cookies.for_spotdl(cfg)
    args += [str(extra) for extra in dl.get("extra_args", [])]
    return args


def find_refusal(printed: str, cfg: MusicConfig) -> None:
    """
    Raise `YouTubeRefusesError` when that is why spotDL, which `printed` this, did not get a song, or `FullDiskError`.

    It names only the video that it could not download, so YouTube is asked for that one.
    """
    look_for_full_disk(printed)
    look_for_refusal(printed)
    if failed := _FAILED_VIDEO.search(printed):
        try:
            ask_for(failed[1], cfg)
        except YouTubeRefusesError:
            raise
        except MusicctlError as exc:
            log.debug("%s: %s", failed[1], exc)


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
    check: Callable[[Path], None] = lambda _song: None,
) -> TrackResult:
    """
    Download a Spotify URL or `Artist - Title` query with spotDL.

    With `on_progress`, spotDL runs under the progress-hook helper for byte-level progress. `check` gets the song
    before it is in the library, or the one that has its name there; what it raises keeps the new one out.

    Raises:
        DownloadError: If spotDL fails or reports no output file.
    """
    spotdl = find_spotdl()
    if dry_run:
        return TrackResult(path=cfg.tracks_dir / f"{query}.{cfg.audio_format}", label=query, duration=0)

    with unfinished(cfg.tracks_dir) as folder, tempfile.TemporaryDirectory(prefix="musicctl-") as tmp:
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
        proc = Popen(cmd, folder, cwd=folder, stdout=PIPE, stderr=STDOUT, bufsize=1)
        output = stream_output(proc, on_progress)
        code = proc.wait()
        find_refusal("\n".join(output), cfg)
        if code != 0:
            raise DownloadError(f"spotDL cannot get “{query}”: {reason('\n'.join(output))}")
        paths = read_m3u_paths(m3u_path, folder)
        if not paths or not paths[0].is_file():
            raise DownloadError(f"spotdl produced no output file for: {query}")
        if len(paths) > 1:
            raise DownloadError(f"This link has {len(paths)} songs. Add each by its own link: {query}")
        there = cfg.tracks_dir / paths[0].name
        check(there if there.is_file() else paths[0])
        path = bring_in(paths[0], cfg.tracks_dir)
    label, dur = probe_audio(path)
    return TrackResult(path=path, label=label, duration=dur, reused=False)

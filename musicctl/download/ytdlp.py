"""Downloads through yt-dlp (YouTube URLs and `ytsearch1:` queries)."""

from __future__ import annotations

import logging
import re
import tempfile
from pathlib import Path
from subprocess import PIPE, STDOUT

from ..core.config import MusicConfig
from ..core.jobs import Popen
from ..core.models import TrackResult
from ..core.naming import sanitize_filename
from .probe import probe_audio
from .progress import ProgressCallback
from .tools import find_ytdlp

log = logging.getLogger("musicctl")

_PERCENT = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")


def _command(cfg: MusicConfig, out_tpl: str) -> list[str]:
    return [
        *(find_ytdlp(), "--no-playlist", "-x"),
        *("--audio-format", cfg.audio_format, "--audio-quality", "0"),
        *("--embed-thumbnail", "--add-metadata"),
        *("--paths", f"home:{cfg.tracks_dir}", "-o", out_tpl),
        *("--print", "after_move:filepath", "--newline", "--progress"),
        *("--encoding", "utf-8"),  # of what it prints; its .exe takes that of the country
    ]


def _report(line: str, on_progress: ProgressCallback) -> None:
    """Tell the progress that a line of yt-dlp's output stands for."""
    if m := _PERCENT.search(line):
        # Map download 0..100% -> 10..90% (leaving 90..100% for ffmpeg/tagging)
        dl_pct = float(m.group(1))
        on_progress(10.0 + dl_pct * 0.8, f"Downloading ({dl_pct:.0f}%)")
    elif "[ExtractAudio]" in line:
        on_progress(92.0, "Converting audio")
    elif "[Metadata]" in line or "[EmbedThumbnail]" in line:
        on_progress(97.0, "Embedding metadata")


def _run(cmd: list[str], target: str, tracks_dir: Path, on_progress: ProgressCallback | None) -> list[str]:
    """The lines that yt-dlp prints. Raises `RuntimeError` when it fails."""
    lines: list[str] = []
    # Unfinished files stay in a folder of their own, on the same disk, until yt-dlp moves the result.
    with tempfile.TemporaryDirectory(prefix=".musicctl-", dir=tracks_dir) as tmp:
        proc = Popen([*cmd, "--paths", f"temp:{tmp}", target], stdout=PIPE, stderr=STDOUT, bufsize=1)
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            if line := raw_line.strip():
                lines.append(line)
                if on_progress:
                    _report(line, on_progress)
        ret = proc.wait()
    if ret != 0:
        raise RuntimeError("yt-dlp failed:\n" + "\n".join(lines[-10:]))
    return lines


def download_via_ytdlp(
    target: str,
    cfg: MusicConfig,
    artist: str = "",
    title: str = "",
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
) -> TrackResult:
    """Download a YouTube URL or `ytsearch1:` query using yt-dlp."""
    if artist and title:
        out_tpl = f"{sanitize_filename(artist)} - {sanitize_filename(title)}.%(ext)s"
    else:
        out_tpl = "%(artist,uploader)s - %(title)s.%(ext)s"

    cmd = _command(cfg, out_tpl)
    cfg.tracks_dir.mkdir(parents=True, exist_ok=True)
    if dry_run:
        label = f"{artist} - {title}" if artist and title else target
        return TrackResult(path=cfg.tracks_dir / f"{label}.{cfg.audio_format}", label=label, duration=0)

    log.debug("Running yt-dlp: %s", " ".join([*cmd, target]))
    if on_progress:
        on_progress(5.0, "Fetching video info")
    lines = _run(cmd, target, cfg.tracks_dir, on_progress)
    file_candidates = [ln for ln in lines if Path(ln).is_relative_to(cfg.tracks_dir) and Path(ln).is_file()]
    if not file_candidates:
        raise RuntimeError("yt-dlp completed but did not report output file path.")
    out_path = Path(file_candidates[-1])

    if on_progress:
        on_progress(100.0, "Done")
    label, dur = probe_audio(out_path)
    return TrackResult(path=out_path, label=label, duration=dur, reused=False)

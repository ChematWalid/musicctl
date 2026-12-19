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
from .tools import find_bin

log = logging.getLogger("musicctl")


def download_via_ytdlp(
    target: str,
    cfg: MusicConfig,
    artist: str = "",
    title: str = "",
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
) -> TrackResult:
    """Download a YouTube URL or `ytsearch1:` query using yt-dlp."""
    ytdlp = find_bin(
        "yt-dlp",
        (str(Path("~/.local/share/uv/tools/spotdl/bin/yt-dlp").expanduser()),),
    )
    cfg.tracks_dir.mkdir(parents=True, exist_ok=True)

    if artist and title:
        out_tpl = f"{sanitize_filename(artist)} - {sanitize_filename(title)}.%(ext)s"
    else:
        out_tpl = "%(artist,uploader)s - %(title)s.%(ext)s"

    if dry_run:
        label = f"{artist} - {title}" if artist and title else target
        return TrackResult(path=cfg.tracks_dir / f"{label}.{cfg.audio_format}", label=label, duration=0)

    cmd = [
        ytdlp,
        "--no-playlist",
        "-x",
        "--audio-format",
        cfg.audio_format,
        "--audio-quality",
        "0",
        "--embed-thumbnail",
        "--add-metadata",
        "--paths",
        f"home:{cfg.tracks_dir}",
        "-o",
        out_tpl,
        "--print",
        "after_move:filepath",
        "--newline",
        "--progress",
    ]
    log.debug("Running yt-dlp: %s", " ".join([*cmd, target]))
    if on_progress:
        on_progress(5.0, "Fetching video info")

    pct_re = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
    lines: list[str] = []
    # Unfinished files stay in a folder of their own, on the same disk, until yt-dlp moves the result.
    with tempfile.TemporaryDirectory(prefix=".musicctl-", dir=cfg.tracks_dir) as tmp:
        proc = Popen([*cmd, "--paths", f"temp:{tmp}", target], stdout=PIPE, stderr=STDOUT, bufsize=1)
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line:
                continue
            lines.append(line)
            m = pct_re.search(line)
            if m and on_progress:
                # Map download 0..100% -> 10..90% (leaving 90..100% for ffmpeg/tagging)
                dl_pct = float(m.group(1))
                on_progress(10.0 + dl_pct * 0.8, f"Downloading ({dl_pct:.0f}%)")
            elif "[ExtractAudio]" in line and on_progress:
                on_progress(92.0, "Converting audio")
            elif ("[Metadata]" in line or "[EmbedThumbnail]" in line) and on_progress:
                on_progress(97.0, "Embedding metadata")

        ret = proc.wait()
    if ret != 0:
        raise RuntimeError("yt-dlp failed:\n" + "\n".join(lines[-10:]))

    file_candidates = [ln for ln in lines if ln.startswith(str(cfg.tracks_dir)) and Path(ln).is_file()]
    if not file_candidates:
        raise RuntimeError("yt-dlp completed but did not report output file path.")
    out_path = Path(file_candidates[-1])

    if on_progress:
        on_progress(100.0, "Done")
    label, dur = probe_audio(out_path)
    return TrackResult(path=out_path, label=label, duration=dur, reused=False)

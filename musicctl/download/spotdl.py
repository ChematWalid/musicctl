"""Downloads through spotDL (Spotify URLs and text searches) with byte-level progress."""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path

from ..core.config import MusicConfig
from ..core.models import TrackResult
from .probe import probe_audio
from .progress import ProgressCallback
from .tools import find_bin

log = logging.getLogger("musicctl")


def resolve_spotdl_python(spotdl_bin: str) -> str | None:
    """Interpreter of the spotdl install (from its shebang), used to import spotdl/ytmusicapi."""
    try:
        first_line = Path(spotdl_bin).read_text(encoding="utf-8", errors="ignore").splitlines()[0]
        if first_line.startswith("#!"):
            interp = first_line[2:].strip().split()[0]
            if Path(interp).is_file():
                return interp
    except (OSError, IndexError) as exc:
        log.debug("Could not read spotdl shebang from %s: %s", spotdl_bin, exc)
    return None


def download_via_spotdl(
    query: str,
    cfg: MusicConfig,
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
) -> TrackResult:
    """Download a Spotify URL or `Artist - Title` query using spotDL with real byte-level progress."""
    spotdl = find_bin(
        "spotdl",
        (str(Path("~/.local/bin/spotdl").expanduser()),),
    )
    cfg.tracks_dir.mkdir(parents=True, exist_ok=True)

    if dry_run:
        return TrackResult(path=cfg.tracks_dir / f"{query}.{cfg.audio_format}", label=query, duration=0)

    dl_cfg = cfg.raw.get("download", {})
    with tempfile.TemporaryDirectory(prefix="musicctl-") as tmp:
        m3u_path = Path(tmp) / "out.m3u8"
        spotdl_args = [
            "download",
            query,
            "--output",
            str(cfg.tracks_dir / "{artists} - {title}.{output-ext}"),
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
        if dl_cfg.get("audio_providers"):
            spotdl_args.append("--audio")
            spotdl_args.extend(str(p) for p in dl_cfg["audio_providers"])
        if dl_cfg.get("lyrics_providers"):
            spotdl_args.append("--lyrics")
            spotdl_args.extend(str(p) for p in dl_cfg["lyrics_providers"])
        for extra in dl_cfg.get("extra_args", []):
            spotdl_args.append(str(extra))

        py_bin = resolve_spotdl_python(spotdl)
        if py_bin and on_progress:
            hook_runner = (
                "import sys; "
                "from spotdl.download.progress_handler import SongTracker; "
                "_orig_hook = SongTracker.yt_dlp_progress_hook; "
                "_orig_upd = SongTracker.update; "
                "def _hook(self, data): "
                "  if data.get('status') == 'downloading': "
                "    tb = data.get('total_bytes') or data.get('total_bytes_estimate'); "
                "    db = data.get('downloaded_bytes'); "
                "    if tb and db: "
                "      pct = 20.0 + (db / tb) * 60.0; "
                "      print(f'__PCT__:{pct:.1f}:Downloading ({db*100/tb:.0f}%)', flush=True); "
                "  return _orig_hook(self, data); "
                "def _upd(self, message=''): "
                "  m = str(message); "
                "  if 'Searching' in m: print('__PCT__:10.0:Searching audio', flush=True); "
                "  elif 'audio meta' in m: print('__PCT__:18.0:Fetching metadata', flush=True); "
                "  elif 'Embedding' in m: print('__PCT__:88.0:Embedding tags & lyrics', flush=True); "
                "  elif m in ('Done', 'Skipped'): print(f'__PCT__:100.0:{m}', flush=True); "
                "  return _orig_upd(self, message); "
                "SongTracker.yt_dlp_progress_hook = _hook; "
                "SongTracker.update = _upd; "
                "from spotdl.console import console_entry_point; "
                "sys.argv = ['spotdl', *sys.argv[1:]]; "
                "console_entry_point()"
            )
            cmd = [py_bin, "-c", hook_runner, *spotdl_args]
        else:
            cmd = [spotdl, *spotdl_args]

        log.debug("Running spotdl: %s", " ".join(cmd))
        if on_progress:
            on_progress(5.0, "Resolving track")

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        out_lines: list[str] = []
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("__PCT__:") and on_progress:
                parts = line.split(":", 2)
                if len(parts) == 3:
                    try:
                        on_progress(float(parts[1]), parts[2])
                    except ValueError:
                        log.debug("Ignoring malformed spotdl progress line: %r", line)
                continue
            out_lines.append(line)

        ret = proc.wait()
        if ret != 0 or not m3u_path.is_file():
            raise RuntimeError(f"spotdl failed for query: {query}")

        paths = [
            Path(ln.strip())
            for ln in m3u_path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        if not paths or not paths[0].is_file():
            raise RuntimeError(f"spotdl produced no output file for: {query}")

        out_path = paths[0]
        label, dur = probe_audio(out_path)
        return TrackResult(path=out_path, label=label, duration=dur, reused=False)

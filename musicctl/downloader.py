"""Track resolution & downloading via spotDL and yt-dlp."""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .config import MusicConfig

ProgressCallback = Callable[[float, str], None]

AUDIO_EXTENSIONS = {".mp3", ".opus", ".flac", ".m4a", ".ogg", ".wav"}
YOUTUBE_URL_RE = re.compile(r"^https?://(www\.|music\.)?(youtube\.com|youtu\.be)/", re.IGNORECASE)
SPOTIFY_URL_RE = re.compile(r"^https?://open\.spotify\.com/", re.IGNORECASE)

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class TrackResult:
    """Resolved audio track on disk."""

    path: Path
    label: str
    duration: int
    reused: bool = False


def normalize_key(text: str) -> str:
    """Unicode-safe alphanumeric normalization for fuzzy filename matching."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def sanitize_filename(name: str, fallback: str = "Unknown") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return cleaned or fallback


def find_bin(name: str, extra_candidates: tuple[str, ...] = ()) -> str:
    for candidate in (shutil.which(name), *extra_candidates):
        if candidate and Path(candidate).is_file():
            return candidate
    raise FileNotFoundError(f"Required executable '{name}' not found in PATH.")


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
        text=True,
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


def find_existing_in_tracks(tracks_dir: Path, artist: str = "", title: str = "") -> Path | None:
    """Check if a matching audio file already exists in `tracks_dir`."""
    if not tracks_dir.is_dir() or (not artist and not title):
        return None
    a_key = normalize_key(artist)
    t_key = normalize_key(title)
    for entry in tracks_dir.iterdir():
        if not entry.is_file() or entry.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        stem_norm = normalize_key(entry.stem)
        if t_key and t_key not in stem_norm:
            continue
        if a_key and a_key not in stem_norm:
            continue
        return entry
    return None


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
        out_tpl = str(cfg.tracks_dir / f"{sanitize_filename(artist)} - {sanitize_filename(title)}.%(ext)s")
    else:
        out_tpl = str(cfg.tracks_dir / "%(artist,uploader)s - %(title)s.%(ext)s")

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
        "-o",
        out_tpl,
        "--print",
        "after_move:filepath",
        "--newline",
        "--progress",
        target,
    ]
    log.debug("Running yt-dlp: %s", " ".join(cmd))
    if on_progress:
        on_progress(5.0, "Fetching video info")

    pct_re = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines: list[str] = []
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


def _resolve_spotdl_python(spotdl_bin: str) -> str | None:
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

        py_bin = _resolve_spotdl_python(spotdl)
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


def resolve_and_download(
    cfg: MusicConfig,
    query: str = "",
    artist: str = "",
    title: str = "",
    force_yt: bool = False,
    fallback_yt: bool = True,
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
) -> TrackResult:
    """Resolve an existing file or download from YouTube / Spotify / text query."""
    # 1. Local existing file path directly
    if query and Path(query).expanduser().is_file():
        src = Path(query).expanduser().resolve()
        if on_progress:
            on_progress(100.0, "Reusing local file")
        label, dur = probe_audio(src)
        return TrackResult(path=src, label=label, duration=dur, reused=True)

    # Parse "Artist - Title" if artist/title not split
    if query and not YOUTUBE_URL_RE.match(query) and not SPOTIFY_URL_RE.match(query):
        if not artist and not title and " - " in query:
            artist, title = [part.strip() for part in query.split(" - ", 1)]

    # 2. Reuse if already in Tracks/
    existing = find_existing_in_tracks(cfg.tracks_dir, artist=artist, title=title)
    if existing is not None:
        if on_progress:
            on_progress(100.0, "Already in Tracks/")
        label, dur = probe_audio(existing)
        return TrackResult(path=existing, label=label, duration=dur, reused=True)

    # 3. YouTube URL -> yt-dlp
    if query and YOUTUBE_URL_RE.match(query):
        return download_via_ytdlp(
            query, cfg, artist=artist, title=title, dry_run=dry_run, on_progress=on_progress
        )

    # 4. Spotify URL -> spotdl
    if query and SPOTIFY_URL_RE.match(query):
        return download_via_spotdl(query, cfg, dry_run=dry_run, on_progress=on_progress)

    # 5. Text query ("Artist - Title")
    search_text = f"{artist} - {title}".strip(" -") if (artist or title) else query
    if not search_text:
        raise ValueError("Provide a URL, 'Artist - Title', or --artist/--title.")

    if force_yt:
        return download_via_ytdlp(
            f"ytsearch1:{search_text}",
            cfg,
            artist=artist,
            title=title,
            dry_run=dry_run,
            on_progress=on_progress,
        )

    try:
        return download_via_spotdl(search_text, cfg, dry_run=dry_run, on_progress=on_progress)
    except Exception as exc:
        if not fallback_yt:
            raise
        log.warning("spotDL failed (%s); falling back to yt-dlp search...", exc)
        return download_via_ytdlp(
            f"ytsearch1:{search_text}",
            cfg,
            artist=artist,
            title=title,
            dry_run=dry_run,
            on_progress=on_progress,
        )

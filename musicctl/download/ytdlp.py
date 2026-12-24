"""Searches and downloads on YouTube through yt-dlp."""

from __future__ import annotations

import json
import logging
import re
import tempfile
from functools import partial
from pathlib import Path
from subprocess import PIPE, STDOUT

from ..core.cleaning import clean_song
from ..core.config import MusicConfig
from ..core.jobs import Popen, run
from ..core.models import TrackResult
from ..core.naming import ARTIST_BYTES, TITLE_BYTES, file_stem
from ..core.rewriting import rewriting
from ..core.tag_writing import write_fields
from ..errors import DownloadError, MusicctlError
from ..platform.files import replace
from ..smart.tags import read_tags
from . import cookies
from .patience import look_for_refusal, patiently
from .probe import probe_audio
from .progress import ProgressCallback
from .reasons import look_for_full_disk, reason
from .tools import find_ytdlp
from .video_titles import Video

log = logging.getLogger("musicctl")

AUDIO_FORMATS = {
    **{name: name for name in ("mp3", "opus", "flac", "m4a")},
    "ogg": "vorbis",
    "wav": "wav",
}
"""What downloads can be, as spotDL calls it, with the name that yt-dlp has for it."""
LOSSLESS = ("flac", "wav")
"""Those that have no bit rate to choose."""
RESULTS = 10
"""How many results of a search are looked at."""
ENCODING = ("--encoding", "utf-8")
"""Of what yt-dlp prints; its .exe takes that of the country."""
ARTIST = "artist of the video: "
"""Before what yt-dlp prints of it; nothing follows when YouTube knows only who uploaded the video."""
_PERCENT = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")


def search_videos(text: str, cfg: MusicConfig) -> list[Video]:
    """
    What YouTube finds for `text`, best first. Only the page of results is read, no video.

    shortcut: 10 results; ask for more if the right song is often further down.

    Raises:
        DownloadError: If yt-dlp fails.
        YouTubeRefusesError: If YouTube refuses this computer.
    """
    options = [*ENCODING, *cookies.for_ytdlp(cfg), "--flat-playlist", "--dump-json", "--no-warnings"]
    printed = patiently(lambda: _printed([*options, f"ytsearch{RESULTS}:{text}"], "yt-dlp cannot search"))
    found = [json.loads(line) for line in printed.splitlines() if line.startswith("{")]
    return [
        Video(
            str(entry["id"]),
            str(entry.get("title") or ""),
            str(entry.get("channel") or entry.get("uploader") or ""),
            float(entry.get("duration") or 0),
        )
        for entry in found
        if entry.get("id")
    ]


def ask_for(url: str, cfg: MusicConfig) -> None:
    """
    Ask YouTube for the video `url` without downloading it, as spotDL does not say why it failed.

    Raises:
        DownloadError: If there is something wrong with the video.
        YouTubeRefusesError: If YouTube refuses this computer.
    """
    options = [*ENCODING, *cookies.for_ytdlp(cfg), "--no-playlist", "--simulate"]
    _printed([*options, url], "yt-dlp cannot download it")


def _printed(options: list[str], otherwise: str) -> str:
    done = run([find_ytdlp(), *options], capture_output=True)
    if done.returncode != 0:
        look_for_refusal(done.stderr)
        raise DownloadError(f"{otherwise}: {reason(done.stderr)}")
    return done.stdout


def _command(cfg: MusicConfig, out_tpl: str) -> list[str]:
    return [
        *(find_ytdlp(), "--no-playlist", "-x"),
        *("--audio-format", AUDIO_FORMATS.get(cfg.audio_format, cfg.audio_format), "--audio-quality", "0"),
        *("--embed-thumbnail", "--add-metadata"),
        *("--paths", f"home:{cfg.tracks_dir}", "-o", out_tpl),
        *("--print", f"after_move:{ARTIST}%(artist|)s", "--print", "after_move:filepath"),
        *("--newline", "--progress"),
        *ENCODING,
        *cookies.for_ytdlp(cfg),
    ]


def _report(line: str, on_progress: ProgressCallback) -> None:
    """
    Tell the progress that a line of yt-dlp's output stands for.

    The download is 10 to 90 % of the whole; the rest is for ffmpeg and the tags.
    """
    if m := _PERCENT.search(line):
        dl_pct = float(m.group(1))
        on_progress(10.0 + dl_pct * 0.8, f"Downloading ({dl_pct:.0f}%)")
    elif "[ExtractAudio]" in line:
        on_progress(92.0, "Converting audio")
    elif "[Metadata]" in line or "[EmbedThumbnail]" in line:
        on_progress(97.0, "Embedding metadata")


def _run(cmd: list[str], target: str, tracks_dir: Path, on_progress: ProgressCallback | None) -> list[str]:
    """
    The lines that yt-dlp prints. Raises `DownloadError` when it fails, or `YouTubeRefusesError`.

    Unfinished files stay in a folder of their own, on the same disk, until yt-dlp moves the result.
    """
    lines: list[str] = []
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
        printed = "\n".join(lines)
        look_for_full_disk(printed)
        look_for_refusal(printed)
        raise DownloadError(f"yt-dlp cannot download it: {reason(printed)}")
    return lines


def _name(cfg: MusicConfig, path: Path, artist: str, title: str, is_known: bool) -> Path:
    """
    Tag the new file with the names that were asked for, else with those of its video without the noise.

    Returns where it is: yt-dlp cuts long names, and then other songs could have the same.

    Unless the artist `is_known`, the tag names who uploaded the video, and "Artist - Title" says it better.
    """
    is_cut = False
    try:
        if not (artist and title):
            tags = read_tags(path)
            is_cut = len(tags.artist.encode()) > ARTIST_BYTES or len(tags.title.encode()) > TITLE_BYTES
            by_title = "" if is_known else tags.title.partition(" - ")[0]
            artist, title = clean_song(tags.artist, tags.title, by_title)
        with rewriting(path, cfg.playlists_dir) as copy:
            write_fields(copy, {"artist": [artist] if artist else [], "title": [title] if title else []})
    except MusicctlError as exc:
        log.debug("%s keeps the tags of its video: %s", path.name, exc)
    own = path.with_name(f"{file_stem(artist, title)}{path.suffix}")
    if not is_cut or own.exists():
        return path
    try:
        replace(path, own)
    except OSError as exc:
        log.warning("%s keeps its short name: %s", path.name, exc)
        return path
    return own


def download_via_ytdlp(
    target: str,
    cfg: MusicConfig,
    artist: str = "",
    title: str = "",
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
) -> TrackResult:
    """Download a YouTube URL using yt-dlp. Raises `DownloadError` when it fails, or `YouTubeRefusesError`."""
    if artist and title:
        out_tpl = f"{file_stem(artist, title)}.%(ext)s"
    else:
        out_tpl = f"%(artist,uploader).{ARTIST_BYTES}B - %(title).{TITLE_BYTES}B.%(ext)s"

    cmd = _command(cfg, out_tpl)
    cfg.tracks_dir.mkdir(parents=True, exist_ok=True)
    if dry_run:
        label = f"{artist} - {title}" if artist and title else target
        return TrackResult(path=cfg.tracks_dir / f"{label}.{cfg.audio_format}", label=label, duration=0)

    log.debug("Running yt-dlp: %s", " ".join([*cmd, target]))
    if on_progress:
        on_progress(5.0, "Fetching video info")
    tell = partial(on_progress, 5.0) if on_progress else log.info
    lines = patiently(lambda: _run(cmd, target, cfg.tracks_dir, on_progress), tell)
    file_candidates = [ln for ln in lines if Path(ln).is_relative_to(cfg.tracks_dir) and Path(ln).is_file()]
    if not file_candidates:
        raise DownloadError("yt-dlp completed but did not report output file path.")
    out_path = Path(file_candidates[-1])

    if on_progress:
        on_progress(100.0, "Done")
    out_path = _name(cfg, out_path, artist, title, is_known=ARTIST.strip() not in lines)
    label, dur = probe_audio(out_path)
    return TrackResult(path=out_path, label=label, duration=dur, reused=False)

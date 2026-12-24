"""Downloading Spotify tracks with spotDL in batches, retrying one by one on failure."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from subprocess import PIPE, STDOUT

from ...core import jobs
from ...core.config import MusicConfig
from ...core.downloading import bring_in, unfinished
from ...core.naming import AUDIO_EXTENSIONS
from ...core.progress import StepProgress, no_progress
from ...core.same_song import Recording
from ...download.local import is_track
from ...download.patience import YouTubeRefusesError, patient, patiently
from ...download.same_song import check_file
from ...download.spotdl import find_refusal
from ...download.spotdl_env import OUTPUT_TEMPLATE, read_m3u_paths
from ...smart.tags import read_tags
from ..base import RemoteTrack
from .spotdl_cli import common_args, spotdl_command

log = logging.getLogger("musicctl")

BATCH_SIZE = 25


def _spotdl_download(spotdl_bin: str, cfg: MusicConfig, urls: list[str], m3u_file: Path, folder: Path) -> int:
    """What it prints goes to stderr: stdout is for `--json`."""
    args = [
        "download",
        *urls,
        "--output",
        OUTPUT_TEMPLATE,
        "--overwrite",
        "skip",
        "--m3u",
        str(m3u_file),
        "--simple-tui",
        *common_args(cfg),
    ]
    cmd, env = spotdl_command(spotdl_bin, cfg, args)
    output = jobs.Popen(
        cmd,
        folder,
        env=env,
        cwd=folder,
        stdout=PIPE,
        stderr=STDOUT,
        bufsize=1,
        errors="replace",
    )
    printed = []
    assert output.stdout is not None
    for line in output.stdout:
        print(line, end="", file=sys.stderr, flush=True)
        printed.append(line)
    code = output.wait()
    find_refusal("".join(printed), cfg)
    return code


def _download(
    spotdl_bin: str, cfg: MusicConfig, tracks: list[RemoteTrack], m3u_file: Path, folder: Path
) -> int:
    """The exit code of spotDL, 0 when YouTube refuses: then the `tracks` are left for later."""
    try:
        return patiently(lambda: _spotdl_download(spotdl_bin, cfg, [t.url for t in tracks], m3u_file, folder))
    except YouTubeRefusesError:
        for track in tracks:
            track.trouble.later = True
        return 0


def _is_other(path: Path, tracks: list[RemoteTrack]) -> bool:
    """Whether the file is not the song that its name says, such as an hour of it; its tracks then get to know."""
    named = [t for t in tracks if is_track(path.stem, t.primary_artist, t.title)]
    others = [check_file(path, Recording(t.title, t.artists, t.duration)) for t in named]
    if not others or None in others:
        return False
    for track, other in zip(named, others, strict=True):
        if other:
            track.trouble.why = f"spotDL found another one, which was not kept: {other.why}"
            track.trouble.url = other.url
    return True


def _bring_in(folder: Path, tracks: list[RemoteTrack], tracks_dir: Path, finished: bool) -> None:
    """Take the songs of `folder` into the library. When spotDL was stopped, only those with tags, its last step."""
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in AUDIO_EXTENSIONS or not (finished or read_tags(path).title):
            continue
        if not _is_other(path, tracks):
            bring_in(path, tracks_dir)


def _download_batch(
    spotdl_bin: str, cfg: MusicConfig, batch: list[RemoteTrack], workdir: Path, name: str
) -> list[Path]:
    """All at once, then one by one if that fails. Returns those that spotDL names and that were kept."""
    files = [workdir / f"{name}.m3u8"]
    finished = False
    with unfinished(cfg.tracks_dir) as folder:
        try:
            code = _download(spotdl_bin, cfg, batch, files[0], folder)
            if code != 0 and len(batch) > 1:
                log.warning(
                    "%s exited with code %d; retrying songs individually so one bad song doesn't block others...",
                    *(name, code),
                )
                for idx, track in enumerate(batch):
                    files.append(workdir / f"{name}_{idx}.m3u8")
                    _download(spotdl_bin, cfg, [track], files[-1], folder)
            elif code != 0:
                log.warning("spotdl download exited with code %d.", code)
            finished = True
        finally:
            _bring_in(folder, batch, cfg.tracks_dir, finished)
    reported = [path for file in files for path in read_m3u_paths(file, cfg.tracks_dir)]
    return [path for path in reported if path.is_file()]


def download_tracks(
    spotdl_bin: str,
    cfg: MusicConfig,
    tracks: list[RemoteTrack],
    workdir: Path,
    progress: StepProgress = no_progress,
) -> list[Path]:
    """
    Download `tracks` in batches of 25. A failing batch is retried track by track so one
    bad track does not block the others. When YouTube refuses, what is left is marked in its `trouble`.

    A file that is another song by its tags or its length is not kept.

    Returns:
        Audio paths spotDL reported writing (used to match tracks whose names differ).
    """
    reported: list[Path] = []
    with patient():
        for start in range(0, len(tracks), BATCH_SIZE):
            batch = [t for t in tracks[start : start + BATCH_SIZE] if t.url]
            if not batch:
                continue
            end = min(start + BATCH_SIZE, len(tracks))
            log.info("Downloading batch %d-%d of %d...", start + 1, end, len(tracks))
            reported += _download_batch(spotdl_bin, cfg, batch, workdir, f"batch_{start + 1}-{end}")
            progress(end, len(tracks), f"Downloaded batch {start + 1}-{end}")
    return reported

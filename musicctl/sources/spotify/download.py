"""Downloading Spotify tracks with spotDL in batches, retrying one by one on failure."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from subprocess import PIPE, STDOUT

from ...core import jobs
from ...core.config import MusicConfig
from ...core.progress import StepProgress, no_progress
from ...core.same_song import Recording
from ...download.local import is_track
from ...download.patience import YouTubeRefusesError, patient, patiently
from ...download.same_song import check_file, drop_new
from ...download.spotdl import find_refusal
from ...download.spotdl_env import OUTPUT_TEMPLATE, read_m3u_paths
from ..base import RemoteTrack
from .spotdl_cli import common_args, spotdl_command

log = logging.getLogger("musicctl")

BATCH_SIZE = 25


def _spotdl_download(spotdl_bin: str, cfg: MusicConfig, urls: list[str], m3u_file: Path) -> int:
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
        cfg.tracks_dir,
        env=env,
        cwd=cfg.tracks_dir,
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


def _download(spotdl_bin: str, cfg: MusicConfig, tracks: list[RemoteTrack], m3u_file: Path) -> int:
    """The exit code of spotDL, 0 when YouTube refuses: then the `tracks` are left for later."""
    try:
        return patiently(lambda: _spotdl_download(spotdl_bin, cfg, [t.url for t in tracks], m3u_file))
    except YouTubeRefusesError:
        for track in tracks:
            track.trouble.later = True
        return 0


def _without_others(paths: list[Path], tracks: list[RemoteTrack], before: set[str]) -> list[Path]:
    """`paths` without files that are not their song, such as an hour of it; new ones of these are deleted."""
    kept = []
    for path in paths:
        named = [t for t in tracks if is_track(path.stem, t.primary_artist, t.title)]
        if not path.is_file() or path.name in before or not named:
            kept.append(path)
            continue
        others = [check_file(path, Recording(t.title, t.artists, t.duration)) for t in named]
        if None in others:
            kept.append(path)
        elif other := others[0]:
            for track in named:
                track.trouble.why = f"spotDL found another one, which was not kept: {other.why}"
                track.trouble.url = other.url
            drop_new(path, before)
    return kept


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
    cfg.tracks_dir.mkdir(parents=True, exist_ok=True)
    before = {path.name for path in cfg.tracks_dir.iterdir()}
    reported: list[Path] = []
    with patient():
        for start in range(0, len(tracks), BATCH_SIZE):
            batch = [t for t in tracks[start : start + BATCH_SIZE] if t.url]
            if not batch:
                continue
            end = min(start + BATCH_SIZE, len(tracks))
            log.info("Downloading batch %d-%d of %d...", start + 1, end, len(tracks))
            files = [workdir / f"downloaded_{start}.m3u8"]
            code = _download(spotdl_bin, cfg, batch, files[0])
            if code != 0 and len(batch) > 1:
                log.warning(
                    "Batch %d-%d exited with code %d; retrying songs individually so one bad song doesn't block others...",
                    *(start + 1, end, code),
                )
                for idx, track in enumerate(batch):
                    files.append(workdir / f"downloaded_{start}_{idx}.m3u8")
                    _download(spotdl_bin, cfg, [track], files[-1])
            elif code != 0:
                log.warning("spotdl download exited with code %d.", code)
            reported += [path for file in files for path in read_m3u_paths(file, cfg.tracks_dir)]
            progress(end, len(tracks), f"Downloaded batch {start + 1}-{end}")
    return _without_others(reported, tracks, before)

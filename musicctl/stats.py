"""Library and listening-history statistics using cliamp history."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import MusicConfig
from .downloader import AUDIO_EXTENSIONS
from .playlist_ops import parse_m3u8

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class HistoryStats:
    total_plays: int
    top_tracks: list[tuple[str, int]]
    top_artists: list[tuple[str, int]]


def load_cliamp_history(limit: int = 0) -> list[dict[str, Any]]:
    """Fetch playback history entries from `cliamp history --json`."""
    cliamp_bin = shutil.which("cliamp")
    if not cliamp_bin:
        return []
    proc = subprocess.run(
        [cliamp_bin, "history", "--limit", str(limit), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    try:
        data = json.loads(proc.stdout)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError as exc:
        log.warning("cliamp history returned invalid JSON: %s", exc)
        return []


def analyze_history(top_n: int = 10) -> HistoryStats:
    """Compute most-played tracks and artists from cliamp history."""
    entries = load_cliamp_history(0)
    track_counts: Counter[str] = Counter()
    artist_counts: Counter[str] = Counter()

    for entry in entries:
        title = str(entry.get("title") or "").strip()
        if not title and entry.get("path"):
            title = Path(str(entry["path"])).stem
        if not title:
            continue
        track_counts[title] += 1
        if " - " in title:
            artists_part = title.split(" - ", 1)[0]
            for artist in artists_part.split(","):
                a = artist.strip()
                if a:
                    artist_counts[a] += 1

    return HistoryStats(
        total_plays=len(entries),
        top_tracks=track_counts.most_common(top_n),
        top_artists=artist_counts.most_common(top_n),
    )


def gather_library_stats(cfg: MusicConfig, top_n: int = 10) -> dict[str, Any]:
    """Collect track count, disk usage, playlist counts, and listening stats."""
    track_files = (
        [p for p in cfg.tracks_dir.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS]
        if cfg.tracks_dir.is_dir()
        else []
    )
    total_bytes = sum(p.stat().st_size for p in track_files)
    playlists = []
    if cfg.playlists_dir.is_dir():
        for m3u8 in sorted(cfg.playlists_dir.glob("*.m3u8")):
            entries = parse_m3u8(m3u8)
            playlists.append({"name": m3u8.stem, "tracks": len(entries)})

    hist = analyze_history(top_n=top_n)
    return {
        "tracks_dir": str(cfg.tracks_dir),
        "unique_tracks": len(track_files),
        "total_mib": round(total_bytes / (1024**2), 1),
        "playlists": playlists,
        "total_plays": hist.total_plays,
        "top_tracks": [{"track": t, "plays": c} for t, c in hist.top_tracks],
        "top_artists": [{"artist": a, "plays": c} for a, c in hist.top_artists],
    }

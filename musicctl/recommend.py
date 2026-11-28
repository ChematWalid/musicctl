"""Song recommendation engine powered by ytmusicapi + local library/history."""

from __future__ import annotations

import json
import logging
import random
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import MusicConfig
from .downloader import _resolve_spotdl_python, find_existing_in_tracks, normalize_key, sanitize_filename
from .playlist_ops import parse_m3u8, resolve_playlist_name
from .stats import analyze_history

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class Recommendation:
    """Single recommended track."""

    artist: str
    title: str
    video_id: str
    url: str
    seed: str

    @property
    def label(self) -> str:
        return f"{self.artist} - {self.title}"


def next_available_playlist_name(playlists_dir: Path, base_name: str, overwrite: bool = False) -> str:
    """Return `base_name` or `base_name (N)` avoiding collisions unless `overwrite=True`."""
    safe_base = resolve_playlist_name(playlists_dir, sanitize_filename(base_name, "Recommendation"))
    if overwrite or not (playlists_dir / f"{safe_base}.m3u8").exists():
        return safe_base
    n = 2
    while (playlists_dir / f"{safe_base} ({n}).m3u8").exists():
        n += 1
    return f"{safe_base} ({n})"


def daily_playlist_name() -> str:
    """Return e.g. 'Monday Recommendation' for today's weekday."""
    return f"{datetime.now().strftime('%A')} Recommendation"


def pick_seeds(
    cfg: MusicConfig,
    from_playlists: list[str],
    explicit_seeds: list[str],
    from_history: bool,
    max_seeds: int = 5,
) -> list[str]:
    """Select seed track labels from explicit args, playlists, or cliamp history."""
    if explicit_seeds:
        return explicit_seeds[:max_seeds]

    candidates: list[str] = []
    if from_playlists:
        for pl in from_playlists:
            safe = resolve_playlist_name(cfg.playlists_dir, pl)
            entries = parse_m3u8(cfg.playlists_dir / f"{safe}.m3u8")
            candidates.extend(e.label for e in entries if e.label)
        if candidates:
            random.shuffle(candidates)
            return list(dict.fromkeys(candidates))[:max_seeds]

    if from_history or not from_playlists:
        hist = analyze_history(top_n=max_seeds * 3)
        if hist.top_tracks:
            top = [t for t, _ in hist.top_tracks]
            # Mix top played + slight randomness for daily variety
            head = top[: max(2, max_seeds // 2)]
            rest = top[len(head) :]
            random.shuffle(rest)
            return (head + rest)[:max_seeds]

    # Fallback: sample from any local .m3u8 playlist
    if cfg.playlists_dir.is_dir():
        for m3u8 in sorted(cfg.playlists_dir.glob("*.m3u8")):
            if "Recommendation" in m3u8.stem:
                continue
            entries = parse_m3u8(m3u8)
            candidates.extend(e.label for e in entries if e.label)
    if candidates:
        random.shuffle(candidates)
        return list(dict.fromkeys(candidates))[:max_seeds]

    return []


def fetch_recommendations(
    cfg: MusicConfig,
    seeds: list[str],
    size: int = 15,
    include_known: bool = False,
) -> list[Recommendation]:
    """Query YouTube Music radio/up-next for `seeds` and return `size` recommendations."""
    if not seeds:
        raise ValueError("No seed songs found. Play some tracks first or pass --from / --seed.")

    spotdl_bin = shutil.which("spotdl") or str(Path("~/.local/bin/spotdl").expanduser())
    py_bin = _resolve_spotdl_python(spotdl_bin)
    if not py_bin:
        raise RuntimeError("Could not locate spotdl Python environment with ytmusicapi.")

    helper = r"""
import json, sys
from ytmusicapi import YTMusic

seeds = json.loads(sys.argv[1])
ytm = YTMusic()
results = []

for seed in seeds:
    try:
        found = ytm.search(seed, filter="songs", limit=1)
        if not found:
            found = ytm.search(seed, filter="videos", limit=1)
        if not found:
            continue
        vid = found[0].get("videoId")
        if not vid:
            continue
        watch = ytm.get_watch_playlist(videoId=vid, limit=25)
        for tr in watch.get("tracks", []):
            tvid = tr.get("videoId")
            title = tr.get("title") or ""
            artists = ", ".join(a.get("name", "") for a in (tr.get("artists") or []) if a.get("name"))
            if not tvid or not title or not artists:
                continue
            results.append({
                "artist": artists,
                "title": title,
                "video_id": tvid,
                "url": f"https://music.youtube.com/watch?v={tvid}",
                "seed": seed,
            })
    except Exception as exc:  # one bad seed must not abort the others; reported on stderr
        print(f"seed {seed!r} failed: {exc}", file=sys.stderr)
        continue

print(json.dumps(results, ensure_ascii=False))
"""
    proc = subprocess.run(
        [py_bin, "-c", helper, json.dumps(seeds)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"ytmusicapi recommendation query failed: {proc.stderr.strip()}")
    for line in proc.stderr.splitlines():
        if line.strip():
            log.warning("ytmusicapi: %s", line.strip())

    raw_items = json.loads(proc.stdout)
    seed_keys = {normalize_key(s) for s in seeds}
    seen_keys: set[str] = set()
    recs: list[Recommendation] = []

    for item in raw_items:
        artist = item["artist"]
        title = item["title"]
        key = normalize_key(f"{artist} - {title}")
        if not key or key in seen_keys or key in seed_keys:
            continue
        if not include_known:
            primary_artist = artist.split(",")[0].strip()
            if find_existing_in_tracks(cfg.tracks_dir, artist=primary_artist, title=title) is not None:
                continue
        seen_keys.add(key)
        recs.append(
            Recommendation(
                artist=artist,
                title=title,
                video_id=item["video_id"],
                url=item["url"],
                seed=item["seed"],
            )
        )
        if len(recs) >= size:
            break

    return recs

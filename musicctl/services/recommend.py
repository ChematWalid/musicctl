"""Song recommendation engine powered by ytmusicapi + local library/history."""

from __future__ import annotations

import json
import logging
import random
from dataclasses import dataclass, field
from datetime import datetime

from ..core.config import MusicConfig
from ..core.merged import merged_files
from ..core.naming import normalize_key, sanitize_filename
from ..core.store import PlaylistStore
from ..download.local import find_existing_in_tracks
from ..download.spotdl_env import run_json_helper
from ..helpers import HELPERS_DIR
from ..history import HISTORY
from ..history.stats import analyze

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
        """`Artist - Title`."""
        return f"{self.artist} - {self.title}"


@dataclass(frozen=True)
class SeedSpec:
    """What recommendations are based on; without any of these, the listening history.

    Attributes:
        artists: Artist radios (the artist and similar ones).
        genres / tags: Tracks of YouTube Music playlists found for the genre, mood or theme.
    """

    playlists: list[str] = field(default_factory=list)
    songs: list[str] = field(default_factory=list)
    history: bool = False
    artists: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


def resolve_seeds(store: PlaylistStore, spec: SeedSpec, history_source: str) -> list[dict[str, str]]:
    """`{"kind": "song" | "artist" | "theme", "text"}` seeds for the YouTube Music helper."""
    seeds = [{"kind": "artist", "text": a} for a in spec.artists]
    seeds += [{"kind": "theme", "text": t} for t in (*spec.genres, *spec.tags)]
    if not seeds or spec.songs or spec.playlists or spec.history:
        songs = pick_seeds(store, spec.playlists, spec.songs, spec.history, history_source=history_source)
        seeds += [{"kind": "song", "text": s} for s in songs]
    return seeds


def next_available_playlist_name(store: PlaylistStore, base_name: str, overwrite: bool = False) -> str:
    """Return `base_name` or `base_name (N)` avoiding collisions unless `overwrite=True`."""
    safe_base = store.resolve(sanitize_filename(base_name, "Recommendation"))
    if overwrite or not store.exists(safe_base):
        return safe_base
    n = 2
    while store.exists(f"{safe_base} ({n})"):
        n += 1
    return f"{safe_base} ({n})"


def daily_playlist_name() -> str:
    """Return e.g. 'Monday Recommendation' for today's weekday."""
    return f"{datetime.now().strftime('%A')} Recommendation"


def pick_seeds(
    store: PlaylistStore,
    from_playlists: list[str],
    explicit_seeds: list[str],
    from_history: bool,
    max_seeds: int = 5,
    history_source: str = "cliamp",
) -> list[str]:
    """Select seed track labels from explicit args, playlists, or cliamp history."""
    if explicit_seeds:
        return explicit_seeds[:max_seeds]

    candidates: list[str] = []
    if from_playlists:
        for pl in from_playlists:
            entries = store.load(store.resolve(pl))
            candidates.extend(e.label for e in entries if e.label)
        if candidates:
            random.shuffle(candidates)
            return list(dict.fromkeys(candidates))[:max_seeds]

    if from_history or not from_playlists:
        hist = analyze(HISTORY.get(history_source).plays(store.cfg), top_n=max_seeds * 3)
        if hist.top_tracks:
            top = [t for t, _ in hist.top_tracks]
            # Mix top played + slight randomness for daily variety
            head = top[: max(2, max_seeds // 2)]
            rest = top[len(head) :]
            random.shuffle(rest)
            return (head + rest)[:max_seeds]

    # Fallback: sample from any local .m3u8 playlist
    for name in store.names():
        if "Recommendation" in name:
            continue
        entries = store.load(name)
        candidates.extend(e.label for e in entries if e.label)
    if candidates:
        random.shuffle(candidates)
        return list(dict.fromkeys(candidates))[:max_seeds]

    return []


def fetch_recommendations(
    cfg: MusicConfig,
    seeds: list[dict[str, str]],
    size: int = 15,
    include_known: bool = False,
) -> list[Recommendation]:
    """Query YouTube Music for `seeds` (see `resolve_seeds`) and return `size` recommendations."""
    if not seeds:
        raise ValueError(
            "No seed songs found. Play some tracks first or pass --from, --seed, --artist, --genre or --tag."
        )

    raw_items = run_json_helper(HELPERS_DIR / "ytm_radio.py", json.dumps(seeds), what="YouTube Music radio")
    seed_keys = {normalize_key(s["text"]) for s in seeds if s["kind"] == "song"}
    seen_keys: set[str] = set()
    recs: list[Recommendation] = []
    merged = merged_files(cfg)

    for item in raw_items:
        artist = item["artist"]
        title = item["title"]
        key = normalize_key(f"{artist} - {title}")
        if not key or key in seen_keys or key in seed_keys:
            continue
        if not include_known:
            primary_artist = artist.split(",")[0].strip()
            if find_existing_in_tracks(cfg.tracks_dir, primary_artist, title, merged) is not None:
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

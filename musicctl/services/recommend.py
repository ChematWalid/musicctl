"""Song recommendation engine powered by ytmusicapi + local library/history."""

from __future__ import annotations

import json
import logging
import random
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any

from ..core.config import MusicConfig
from ..core.liked import liked_files, liked_name
from ..core.merged import merged_files
from ..core.naming import normalize_key, sanitize_filename
from ..core.store import PlaylistStore
from ..download.local import find_existing_in_tracks
from ..download.providers import NO_NETWORK, OFFLINE, VIDEO_ID, video_url
from ..download.spotdl_env import run_json_helper
from ..errors import MusicctlError, UsageError
from ..helpers import HELPERS_DIR
from ..history import DEFAULT, HISTORY
from ..history.stats import analyze
from .suggestions import Recommendation as Recommendation
from .suggestions import dismissed

log = logging.getLogger("musicctl")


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


def most_played(
    store: PlaylistStore, count: int, history_source: str, avoid: Collection[str] = ()
) -> list[str]:
    """
    Some of the songs that are played most; those in `avoid` only when there are no others.

    The most played ones, and a little chance for variety.
    """
    hist = analyze(HISTORY.get(history_source).plays(store.cfg), top_n=count * 3)
    top = _others([t for t, _ in hist.top_tracks], avoid)
    head = top[: max(2, count // 2)]
    rest = top[len(head) :]
    random.shuffle(rest)
    return (head + rest)[:count]


def _others(songs: list[str], avoid: Collection[str]) -> list[str]:
    return [song for song in songs if song not in avoid] or songs


def pick_seeds(
    store: PlaylistStore,
    from_playlists: list[str],
    explicit_seeds: list[str],
    from_history: bool,
    max_seeds: int = 5,
    history_source: str = DEFAULT,
    avoid: Collection[str] = (),
) -> list[str]:
    """
    Select seed track labels from explicit args, playlists, or the history, rather not from `avoid`.

    Without plays: the liked songs, else any of the playlists.
    """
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

    if (from_history or not from_playlists) and (
        played := most_played(store, max_seeds, history_source, avoid)
    ):
        return played

    for name in [liked_name(store)] if liked_files(store) else store.names():
        if "Recommendation" in name:
            continue
        entries = store.load(name)
        candidates.extend(e.label for e in entries if e.label)
    candidates = _others(list(dict.fromkeys(candidates)), avoid)
    random.shuffle(candidates)
    return candidates[:max_seeds]


def fetch_recommendations(
    cfg: MusicConfig,
    seeds: list[dict[str, str]],
    size: int = 15,
    include_known: bool = False,
    skip: Collection[str] = (),
) -> list[Recommendation]:
    """
    Query YouTube Music for `seeds` (see `resolve_seeds`) and return `size` recommendations.

    Args:
        skip: `Artist - Title` of songs to leave out, besides those the user has dismissed.
    """
    if not seeds:
        raise ValueError(
            "No seed songs found. Play some songs first or pass --from, --seed, --artist, --genre or --tag."
        )

    raw_items = _ask(seeds)
    seed_keys = {normalize_key(s["text"]) for s in seeds if s["kind"] == "song"}
    seen_keys = {normalize_key(label) for label in skip}
    unwanted = dismissed(cfg.state_dir)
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
        song = _suggested(item)
        if song is None or unwanted.has(song):
            continue
        seen_keys.add(key)
        recs.append(song)
        if len(recs) >= size:
            break

    return recs


def _ask(seeds: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The songs that YouTube Music has for `seeds`. Raises `MusicctlError` if it answers for none of them."""
    try:
        songs: list[dict[str, Any]] = run_json_helper(
            HELPERS_DIR / "ytm_radio.py", json.dumps(seeds), what="YouTube Music radio"
        )
    except MusicctlError as exc:
        if OFFLINE.search(str(exc)):
            raise MusicctlError(NO_NETWORK) from exc
        raise
    return songs


def _suggested(item: dict[str, Any]) -> Recommendation | None:
    """One answer of YouTube Music (None: its address is none that can be played)."""
    try:
        url = video_url(item["url"])
    except UsageError as exc:
        log.info("%s", exc)
        return None
    more = {name: item.get(name) for name in ("duration", "album", "thumbnail")}
    return Recommendation(item["artist"], item["title"], url[-VIDEO_ID:], url, item["seed"], **more)

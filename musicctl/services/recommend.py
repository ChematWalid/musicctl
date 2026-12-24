"""Song recommendation engine powered by ytmusicapi + local library/history."""

from __future__ import annotations

import json
import logging
from collections.abc import Collection
from typing import Any

from ..core.config import MusicConfig
from ..core.merged import merged_files
from ..core.naming import normalize_key, sanitize_filename
from ..core.store import PlaylistStore
from ..download.local import find_existing_in_tracks
from ..download.providers import NO_NETWORK, OFFLINE, VIDEO_ID, video_url
from ..download.spotdl_env import run_json_helper
from ..errors import MusicctlError, NothingYetError, UsageError
from ..helpers import HELPERS_DIR
from .seeds import NOTHING
from .suggestions import Recommendation as Recommendation
from .suggestions import dismissed

log = logging.getLogger("musicctl")


def next_available_playlist_name(store: PlaylistStore, base_name: str, overwrite: bool = False) -> str:
    """Return `base_name` or `base_name (N)` avoiding collisions unless `overwrite=True`."""
    safe_base = store.resolve(sanitize_filename(base_name, "Recommendation"))
    if overwrite or not store.exists(safe_base):
        return safe_base
    n = 2
    while store.exists(f"{safe_base} ({n})"):
        n += 1
    return f"{safe_base} ({n})"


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
        raise NothingYetError(NOTHING, action="choose_taste")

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

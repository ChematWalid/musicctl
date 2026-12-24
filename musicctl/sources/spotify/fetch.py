"""Listing Spotify playlists: profile expansion, public playlists via spotapi, the rest via `spotdl save`."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from ...core.config import MusicConfig
from ...download.reasons import reason
from ...download.spotdl_env import run_json_helper
from ...errors import MusicctlError
from ...helpers import HELPERS_DIR
from ...platform.reading import read_text
from ...ui.plural import count
from ..base import FetchRequest, RemoteTrack
from .auth import check_auth, token_file
from .spotdl_cli import common_args, run_spotdl

log = logging.getLogger("musicctl")

USER_URL = re.compile(r"https?://open\.spotify\.com/user/([^/?#\s]+)")
PLAYLIST_URL = re.compile(r"https?://open\.spotify\.com/playlist/[A-Za-z0-9]+")
DEFAULT_QUERIES = ("all-user-playlists",)
"""What is mirrored when nothing is set: all playlists of the account that is logged in."""
OF_THE_ACCOUNT = ("saved", "all-")
"""How the queries begin that need a login."""
PLAYLIST_ID = re.compile(r"playlist/([A-Za-z0-9]+)")
IGNORE_ENTRY = re.compile(r"playlist/([A-Za-z0-9]+)|^([A-Za-z0-9]+)$")


def configured_queries(cfg: MusicConfig, request: FetchRequest) -> list[str]:
    """Queries from the request or `[spotify] queries`, plus `saved` for liked songs."""
    sp = cfg.section("spotify")
    queries = list(request.queries) or [str(q) for q in sp.get("queries", DEFAULT_QUERIES)]
    if (request.include_liked or sp.get("include_liked")) and "saved" not in queries:
        queries.append("saved")
    return queries


def expand_profiles(queries: list[str], failed: list[str]) -> list[str]:
    """Replace Spotify profile URLs with that user's public playlist URLs (adds unreachable and empty ones to `failed`)."""
    expanded: list[str] = []
    for query in queries:
        match = USER_URL.match(query.strip())
        if not match:
            expanded.append(query)
            continue
        user_id = match.group(1)
        log.info("Discovering public playlists for Spotify user: %s", user_id)
        try:
            items = run_json_helper(
                HELPERS_DIR / "spotify_profile_playlists.py", user_id, what=f"Listing playlists of {user_id}"
            )
        except MusicctlError as exc:
            log.error("%s", exc)
            failed.append(query)
            continue
        if not items:
            log.warning("No public playlists found for Spotify user %s.", user_id)
            failed.append(query)
        for item in items:
            log.info("  Found public playlist: %s (%s)", item.get("name"), item.get("url"))
            expanded.append(item["url"])
    return expanded


def drop_ignored(cfg: MusicConfig, queries: list[str]) -> list[str]:
    """Remove playlists listed in `[spotify] ignore_playlists` (URLs or bare ids)."""
    ignore_ids = {
        match.group(1) or match.group(2)
        for item in cfg.section("spotify").get("ignore_playlists", [])
        if (match := IGNORE_ENTRY.search(str(item).strip()))
    }
    kept: list[str] = []
    for query in queries:
        match = PLAYLIST_ID.search(query)
        if match and match.group(1) in ignore_ids:
            log.info("Ignoring playlist per config: %s", query)
            continue
        kept.append(query)
    return kept


def fetch_public(urls: list[str]) -> list[dict[str, Any]] | None:
    """All tracks of public playlists in one spotapi call (no per-track API requests); None on failure."""
    try:
        songs: list[dict[str, Any]] = run_json_helper(
            HELPERS_DIR / "spotify_playlist_tracks.py", json.dumps(urls), what="Fetching public playlists"
        )
    except MusicctlError as exc:
        log.error("%s", exc)
        return None
    return songs


def fetch_with_spotdl_save(
    spotdl_bin: str, cfg: MusicConfig, query: str, save_path: Path
) -> list[dict[str, Any]] | None:
    """Metadata for a non-public query (`saved`, `all-user-playlists`, albums...) via `spotdl save`; None on failure."""
    args = ["save", query, "--save-file", str(save_path), "--lyrics", *common_args(cfg)]
    log.info("Fetching playlist metadata for query: %s", query)
    proc = run_spotdl(spotdl_bin, cfg, args, capture_output=True)
    if proc.returncode != 0:
        log.error("spotdl save failed for '%s': %s", query, reason(proc.stderr or proc.stdout))
        return None
    if not save_path.is_file():
        log.warning("No snapshot file produced for query '%s'.", query)
        return None
    songs: list[dict[str, Any]] = json.loads(read_text(save_path))
    if query == "saved":
        for song in songs:
            if not song.get("list_name"):
                song["list_name"] = "Liked Songs"
    log.info("Fetched %d song entries from '%s'.", len(songs), query)
    return songs


def tell_ended_login(cfg: MusicConfig, failed: list[str]) -> None:
    """When `failed` has what only a login gets: say so if Spotify answers that the saved one has ended."""
    if not token_file().is_file() or not any(query.startswith(OF_THE_ACCOUNT) for query in failed):
        return
    try:
        refused = check_auth(cfg).get("refused")
    except MusicctlError as exc:
        log.debug("The login could not be checked: %s", exc)
        return
    if refused:
        log.error("%s", refused, extra={"action": "login_spotify"})


def fetch_all(spotdl_bin: str, cfg: MusicConfig, request: FetchRequest, workdir: Path) -> list[RemoteTrack]:
    """
    Resolve queries and return every track occurrence across the requested playlists.

    spotDL does not tell an empty playlist from one it could not read.
    """
    queries = drop_ignored(cfg, expand_profiles(configured_queries(cfg, request), request.failed))
    public = [q for q in queries if PLAYLIST_URL.match(q.strip())]
    others = [q for q in queries if not PLAYLIST_URL.match(q.strip())]

    songs: list[dict[str, Any]] = []
    if public:
        log.info("Fetching %s via spotapi...", count(len(public), "public playlist"))
        fetched = fetch_public(public)
        if fetched is None:
            request.failed.extend(public)
        else:
            log.info("Fetched %d song entries across %s.", len(fetched), count(len(public), "playlist"))
            songs += fetched
    for idx, query in enumerate(others):
        saved = fetch_with_spotdl_save(spotdl_bin, cfg, query, workdir / f"query_{idx}.spotdl")
        if not saved:
            request.failed.append(query)
        else:
            songs += saved
    tell_ended_login(cfg, request.failed)
    return request.tracks(songs)

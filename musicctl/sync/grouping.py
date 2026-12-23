"""Which local playlists the tracks of a source belong to."""

from __future__ import annotations

import re
from collections import defaultdict

from ..core.naming import sanitize_filename
from ..core.store import PLAYLIST_FALLBACK_NAME
from ..sources.base import FetchRequest, RemoteTrack


def group_playlists(tracks: list[RemoteTrack]) -> tuple[dict[str, list[RemoteTrack]], dict[str, RemoteTrack]]:
    """
    Group occurrences by playlist and collect unique tracks.

    Playlists sharing a (file) name but not a URL become `Name`, `Name (2)`, ...

    Returns:
        `(playlist name -> occurrences, unique key -> track)`.
    """
    playlists: dict[str, list[RemoteTrack]] = defaultdict(list)
    url_to_name: dict[str, str] = {}
    name_counts: dict[str, int] = defaultdict(int)
    unique: dict[str, RemoteTrack] = {}
    for track in tracks:
        raw_name = sanitize_filename(track.playlist or "Spotify Playlist", PLAYLIST_FALLBACK_NAME)
        key = track.playlist_url or raw_name
        if key not in url_to_name:
            name_counts[raw_name] += 1
            count = name_counts[raw_name]
            url_to_name[key] = raw_name if count == 1 else f"{raw_name} ({count})"
        playlists[url_to_name[key]].append(track)
        uid = track.source_id or track.url
        if uid and uid not in unique:
            unique[uid] = track
    return dict(playlists), unique


def is_empty_remotely(name: str, request: FetchRequest) -> bool:
    """Whether local playlist `name` (maybe numbered `(2)`) is one the source reported as having no tracks."""
    empty = {sanitize_filename(n, PLAYLIST_FALLBACK_NAME) for n in request.empty}
    return re.sub(r" \(\d+\)$", "", name) in empty or name in empty

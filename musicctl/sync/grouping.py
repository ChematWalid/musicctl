"""Which local playlists the tracks of a source belong to."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from itertools import chain, count
from types import MappingProxyType

from ..core.naming import sanitize_filename
from ..core.store import PLAYLIST_FALLBACK_NAME
from ..platform.names import same_file
from ..sources.base import FetchRequest, RemoteTrack

NUMBER = re.compile(r" \(\d+\)$")
"""What tells playlists apart that are called the same on the service."""


def _names(wanted: Mapping[str, str], known: Mapping[str, str]) -> dict[str, str]:
    """
    A local name for each address in `wanted` (address -> name on the service), no two of which are one file.

    `known` has those that addresses have already: they stay, unless the playlist was renamed on the service.
    """
    names: dict[str, str] = {}
    for address, name in wanted.items():
        before = known.get(address, "")
        if NUMBER.sub("", before) in (name, NUMBER.sub("", name)) and before not in names.values():
            names[address] = before
    taken = {same_file(name) for name in known.values()}
    own = {same_file(name) for name in wanted.values()}
    for address, name in wanted.items():
        if address in names:
            continue
        numbered = (f"{name} ({number})" for number in count(2))
        names[address] = next(
            it
            for it in chain([name], numbered)
            if same_file(it) not in taken and (it == name or same_file(it) not in own)
        )
        taken.add(same_file(names[address]))
    return names


def still_known(
    known: Mapping[str, str], tracks: Iterable[RemoteTrack], request: FetchRequest
) -> dict[str, str]:
    """`known` without the playlists that are gone from the service, whose names are free. Only a full fetch tells."""
    there = {track.playlist_url for track in tracks}
    partial = bool(request.queries or request.failed)
    return {
        address: name
        for address, name in known.items()
        if partial or address in there or is_empty_remotely(name, request)
    }


def group_playlists(
    tracks: list[RemoteTrack], known: Mapping[str, str] = MappingProxyType({})
) -> tuple[dict[str, list[RemoteTrack]], dict[str, RemoteTrack]]:
    """
    Group occurrences by playlist and collect unique tracks.

    Playlists sharing a (file) name but not a URL become `Name`, `Name (2)`, ...

    Args:
        known: The names that addresses of playlists have already.

    Returns:
        `(playlist name -> occurrences, unique key -> track)`.
    """
    playlists: dict[str, list[RemoteTrack]] = defaultdict(list)
    wanted: dict[str, str] = {}
    unique: dict[str, RemoteTrack] = {}
    for track in tracks:
        raw_name = sanitize_filename(track.playlist or "Spotify Playlist", PLAYLIST_FALLBACK_NAME)
        key = track.playlist_url or raw_name
        wanted.setdefault(key, raw_name)
        playlists[key].append(track)
        uid = track.source_id or track.url
        if uid and uid not in unique:
            unique[uid] = track
    names = _names(wanted, known)
    return {names[key]: found for key, found in playlists.items()}, unique


def is_empty_remotely(name: str, request: FetchRequest) -> bool:
    """Whether local playlist `name` (maybe numbered `(2)`) is one the source reported as having no tracks."""
    empty = {sanitize_filename(n, PLAYLIST_FALLBACK_NAME) for n in request.empty}
    return NUMBER.sub("", name) in empty or name in empty

"""
Jellyfin: push playlists through its REST API.

Config: `[sinks.jellyfin] enabled = true, url = "http://host:8096", user_id = "<guid>"`,
optional `playlists = [...]`; API key from secret `jellyfin.token`.
"""

from __future__ import annotations

import logging
from itertools import batched
from typing import Any

from ..core.config import MusicConfig
from ..core.models import PlaylistEntry
from ..core.secrets import require_secret
from ..errors import MusicctlError, SettingError
from ..formats.m3u import M3U
from ..remotes import (
    REMOTES,
    RemoteItem,
    RemotePlaylist,
    find_playlist,
    linked_playlist,
    push_finished,
    push_started,
)
from ..ui.plural import count
from .base import SINKS, options
from .http import build_url, request_json
from .remote_match import IDS_PER_REQUEST, Candidate, IdCache, pick_match, search_text

log = logging.getLogger("musicctl")

PAGE_SIZE = 500
TICKS_PER_SECOND = 10_000_000


class JellyfinClient:
    """API-key authenticated Jellyfin calls for one user."""

    def __init__(self, url: str, user_id: str, token: str) -> None:
        self.url, self.user_id = url, user_id
        self.headers = {"Authorization": f'MediaBrowser Client="musicctl", Token="{token}"'}

    def call(
        self, method: str, path: str, params: list[tuple[str, str]] | None = None, body: Any = None
    ) -> Any:
        """JSON request against the server."""
        return request_json(method, build_url(self.url, path, params), self.headers, body)

    def find_item(self, entry: PlaylistEntry) -> str | None:
        """Audio item id for a local entry."""
        params = [
            ("searchTerm", search_text(entry)),
            ("IncludeItemTypes", "Audio"),
            ("Recursive", "true"),
            ("userId", self.user_id),
            ("Fields", "Path"),
            ("Limit", "20"),
        ]
        items = (self.call("GET", "/Items", params) or {}).get("Items", [])
        return pick_match(
            entry,
            [
                Candidate(
                    str(i["Id"]), i.get("Name", ""), ", ".join(i.get("Artists") or []), i.get("Path", "")
                )
                for i in items
            ],
        )

    def playlist_ids(self) -> dict[str, str]:
        """Playlist name -> id for the user."""
        params = [("IncludeItemTypes", "Playlist"), ("Recursive", "true"), ("userId", self.user_id)]
        return {
            str(i["Name"]): str(i["Id"]) for i in (self.call("GET", "/Items", params) or {}).get("Items", [])
        }

    def _entries(self, playlist_id: str) -> list[dict[str, Any]]:
        """Raw entries of a playlist, read page by page."""
        entries: list[dict[str, Any]] = []
        while True:
            params = [
                ("userId", self.user_id),
                ("Fields", "Path"),
                ("StartIndex", str(len(entries))),
                ("Limit", str(PAGE_SIZE)),
            ]
            page = self.call("GET", f"/Playlists/{playlist_id}/Items", params) or {}
            items = page.get("Items", [])
            entries += items
            total = page.get("TotalRecordCount", len(entries))
            if len(entries) >= total:
                return entries
            if not items:
                raise MusicctlError(f"Jellyfin sent only {len(entries)} of {total} playlist entries.")

    def read_playlist(self, playlist_id: str) -> RemotePlaylist:
        """Every track of a playlist."""
        items = [
            RemoteItem(
                str(i.get("Id") or ""),
                i.get("Name") or "",
                ", ".join(i.get("Artists") or []),
                (i.get("RunTimeTicks") or 0) // TICKS_PER_SECOND,
                path=i.get("Path") or "",
            )
            for i in self._entries(playlist_id)
        ]
        return RemotePlaylist(playlist_id, items)

    def existing_items(self, ids: set[str]) -> set[str]:
        """Those `ids` the server still has."""
        found: set[str] = set()
        for chunk in batched(sorted(ids), IDS_PER_REQUEST):
            params = [("Ids", ",".join(chunk)), ("userId", self.user_id)]
            found.update(str(i["Id"]) for i in (self.call("GET", "/Items", params) or {}).get("Items", []))
        return found

    def replace_items(self, playlist_id: str, item_ids: list[str]) -> None:
        """Make the playlist contain exactly `item_ids`, in order."""
        entry_ids = [str(i["PlaylistItemId"]) for i in self._entries(playlist_id) if i.get("PlaylistItemId")]
        path = f"/Playlists/{playlist_id}/Items"
        for chunk in batched(entry_ids, IDS_PER_REQUEST):
            self.call("DELETE", path, [("EntryIds", ",".join(chunk))])
        for chunk in batched(item_ids, IDS_PER_REQUEST):
            self.call("POST", path, [("Ids", ",".join(chunk)), ("userId", self.user_id)])


class JellyfinSink:
    """Creates or replaces Jellyfin playlists (opt-in)."""

    name = "jellyfin"
    description = "Jellyfin server playlists (API push)"

    def _client(self, cfg: MusicConfig) -> JellyfinClient:
        opts = options(cfg, "jellyfin")
        if not opts.get("url") or not opts.get("user_id"):
            raise SettingError("sinks.jellyfin.url", "is needed, and user_id beside it.")
        return JellyfinClient(str(opts["url"]), str(opts["user_id"]), require_secret("jellyfin.token"))

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Off by default."""
        return False

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """No per-write work: pushing happens once per command in `refresh`."""

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Push each playlist; False if unreachable or some tracks are missing on the server."""
        wanted = options(cfg, "jellyfin").get("playlists")
        names = [p for p in playlists if not wanted or p in wanted]
        if dry_run or not names:
            return False
        try:
            client = self._client(cfg)
            cache = IdCache(cfg.state_dir, "jellyfin")
            existing = client.playlist_ids()
            complete = all([self._push(client, cache, cfg, name, existing) for name in names])
            cache.save()
        except MusicctlError as exc:
            log.warning("%s", exc)
            return False
        return complete

    def _push(
        self, client: JellyfinClient, cache: IdCache, cfg: MusicConfig, name: str, existing: dict[str, str]
    ) -> bool:
        entries = M3U.read(cfg.playlists_dir / f"{name}.m3u8")
        playlist_id = linked_playlist(cfg.state_dir, self.name, name, existing)
        ids = cache.match(entries, client.find_item, client.existing_items)
        item_ids = [ids[e.filename] for e in entries if e.filename in ids]
        missing = len(entries) - len(item_ids)
        push_started(cfg.state_dir, self.name, name)
        if playlist_id:
            client.replace_items(playlist_id, item_ids)
        else:
            body = {"Name": name, "Ids": item_ids, "UserId": client.user_id, "MediaType": "Audio"}
            playlist_id = str((client.call("POST", "/Playlists", body=body) or {}).get("Id", ""))
        push_finished(cfg.state_dir, self.name, name, ids, lambda: client.read_playlist(playlist_id))
        if missing:
            log.warning(
                "Jellyfin: %s of '%s' not on the server (rescan the library?)", count(missing, "song"), name
            )
        return missing == 0

    def fetch(self, cfg: MusicConfig, name: str, remote_id: str = "") -> RemotePlaylist:
        """Read one playlist from the server."""
        client = self._client(cfg)
        return client.read_playlist(find_playlist(name, remote_id, client.playlist_ids()))

    def known_ids(self, cfg: MusicConfig) -> dict[str, str]:
        """Ids cached by earlier pushes and pulls."""
        return IdCache(cfg.state_dir, self.name).ids

    def remember(self, cfg: MusicConfig, ids: dict[str, str]) -> None:
        """Cache the ids of pulled tracks."""
        cache = IdCache(cfg.state_dir, self.name)
        cache.ids.update(ids)
        cache.save()

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete the server playlist if it exists."""
        if dry_run:
            return
        try:
            client = self._client(cfg)
            if playlist_id := client.playlist_ids().get(playlist):
                client.call("DELETE", f"/Items/{playlist_id}")
        except MusicctlError as exc:
            log.warning("%s", exc)


SINK = JellyfinSink()
SINKS.register("jellyfin", SINK)
REMOTES.register("jellyfin", SINK)

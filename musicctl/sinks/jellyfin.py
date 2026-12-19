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
from ..errors import MusicctlError
from ..formats.m3u import M3U
from .base import SINKS, options
from .http import build_url, request_json
from .remote_match import Candidate, IdCache, pick_match, search_text

log = logging.getLogger("musicctl")

IDS_PER_REQUEST = 100  # ids travel in the URL; servers reject request lines over 8 KB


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

    def replace_items(self, playlist_id: str, item_ids: list[str]) -> None:
        """Make the playlist contain exactly `item_ids`, in order."""
        current = (self.call("GET", f"/Playlists/{playlist_id}/Items", [("userId", self.user_id)]) or {}).get(
            "Items", []
        )
        entry_ids = [str(i["PlaylistItemId"]) for i in current if i.get("PlaylistItemId")]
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
            raise MusicctlError("[sinks.jellyfin] needs url and user_id.")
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
            complete = all([self._push(client, cache, cfg, name, existing.get(name)) for name in names])
            cache.save()
        except MusicctlError as exc:
            log.warning("%s", exc)
            return False
        return complete

    def _push(
        self, client: JellyfinClient, cache: IdCache, cfg: MusicConfig, name: str, playlist_id: str | None
    ) -> bool:
        item_ids: list[str] = []
        missing = 0
        for entry in M3U.read(cfg.playlists_dir / f"{name}.m3u8"):
            iid = cache.ids.get(entry.filename) or client.find_item(entry)
            if iid is None:
                missing += 1
                continue
            cache.ids[entry.filename] = iid
            item_ids.append(iid)
        if playlist_id:
            client.replace_items(playlist_id, item_ids)
        else:
            client.call(
                "POST",
                "/Playlists",
                body={"Name": name, "Ids": item_ids, "UserId": client.user_id, "MediaType": "Audio"},
            )
        if missing:
            log.warning(
                "Jellyfin: %d track(s) of '%s' are not on the server (rescan the library?)", missing, name
            )
        return missing == 0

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


SINKS.register("jellyfin", JellyfinSink())

"""
Subsonic API servers (Navidrome, Gonic, Airsonic...): push playlists so phone apps that
stream from the server (Symfonium, Tempo, DSub) see them.

Config: `[sinks.subsonic] enabled = true, url = "http://host:4533", user = "me"`,
optional `playlists = [...]`; password from secret `subsonic.password`.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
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

API_VERSION = "1.16.1"
CLIENT = "musicctl"


class SubsonicClient:
    """Token-authenticated Subsonic JSON API calls."""

    def __init__(self, url: str, user: str, password: str) -> None:
        self.url, self.user, self.password = url, user, password

    def call(self, endpoint: str, params: list[tuple[str, str]] | None = None) -> dict[str, Any]:
        """Call `/rest/<endpoint>` and return the `subsonic-response` body."""
        salt = secrets.token_hex(8)
        token = hashlib.md5((self.password + salt).encode()).hexdigest()
        auth = [("u", self.user), ("t", token), ("s", salt), ("v", API_VERSION), ("c", CLIENT), ("f", "json")]
        data = request_json("GET", build_url(self.url, f"/rest/{endpoint}", auth + (params or [])))
        body: dict[str, Any] = (data or {}).get("subsonic-response", {})
        if body.get("status") != "ok":
            error = body.get("error", {})
            raise MusicctlError(f"Subsonic {endpoint} failed: {error.get('message', 'unknown error')}")
        return body

    def find_song(self, entry: PlaylistEntry) -> str | None:
        """Server song id for a local entry (search3 + `pick_match`)."""
        body = self.call(
            "search3",
            [("query", search_text(entry)), ("songCount", "20"), ("artistCount", "0"), ("albumCount", "0")],
        )
        songs = body.get("searchResult3", {}).get("song", [])
        return pick_match(
            entry,
            [
                Candidate(str(s["id"]), s.get("title", ""), s.get("artist", ""), s.get("path", ""))
                for s in songs
            ],
        )

    def playlist_ids(self) -> dict[str, str]:
        """Playlist name -> id."""
        playlists = self.call("getPlaylists").get("playlists", {}).get("playlist", [])
        return {str(p["name"]): str(p["id"]) for p in playlists}


class SubsonicSink:
    """Replaces each server playlist's songs with the local order (opt-in)."""

    name = "subsonic"
    description = "Subsonic/Navidrome server playlists (API push)"

    def _client(self, cfg: MusicConfig) -> SubsonicClient:
        opts = options(cfg, "subsonic")
        if not opts.get("url") or not opts.get("user"):
            raise MusicctlError("[sinks.subsonic] needs url and user.")
        return SubsonicClient(str(opts["url"]), str(opts["user"]), require_secret("subsonic.password"))

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Off by default."""
        return False

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """No per-write work: pushing happens once per command in `refresh`."""

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Push each playlist; False if the server was unreachable or some songs are missing there."""
        wanted = options(cfg, "subsonic").get("playlists")
        names = [p for p in playlists if not wanted or p in wanted]
        if dry_run or not names:
            return False
        try:
            client = self._client(cfg)
            cache = IdCache(cfg.state_dir, "subsonic")
            existing = client.playlist_ids()
            complete = all([self._push(client, cache, cfg, name, existing.get(name)) for name in names])
            cache.save()
        except MusicctlError as exc:
            log.warning("%s", exc)
            return False
        return complete

    def _push(
        self, client: SubsonicClient, cache: IdCache, cfg: MusicConfig, name: str, playlist_id: str | None
    ) -> bool:
        song_ids: list[str] = []
        missing = 0
        for entry in M3U.read(cfg.playlists_dir / f"{name}.m3u8"):
            sid = cache.ids.get(entry.filename) or client.find_song(entry)
            if sid is None:
                missing += 1
                continue
            cache.ids[entry.filename] = sid
            song_ids.append(sid)
        params = [("playlistId", playlist_id)] if playlist_id else [("name", name)]
        client.call("createPlaylist", params + [("songId", s) for s in song_ids])
        if missing:
            log.warning("Subsonic: %d track(s) of '%s' are not on the server (rescan it?)", missing, name)
        return missing == 0

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete the server playlist if it exists."""
        if dry_run:
            return
        try:
            client = self._client(cfg)
            if playlist_id := client.playlist_ids().get(playlist):
                client.call("deletePlaylist", [("id", playlist_id)])
        except MusicctlError as exc:
            log.warning("%s", exc)


SINKS.register("subsonic", SubsonicSink())

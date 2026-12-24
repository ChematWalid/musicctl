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

API_VERSION = "1.16.1"
CLIENT = "musicctl"


class SubsonicError(MusicctlError):
    """The server answered, but refused the request."""


class SubsonicClient:
    """Token-authenticated Subsonic JSON API calls."""

    def __init__(self, url: str, user: str, password: str) -> None:
        self.url, self.user, self.password = url, user, password

    def call(
        self, endpoint: str, params: list[tuple[str, str]] | None = None, once: bool = False
    ) -> dict[str, Any]:
        """Call `/rest/<endpoint>` and return the `subsonic-response` body. `once`: twice does harm."""
        salt = secrets.token_hex(8)
        token = hashlib.md5((self.password + salt).encode()).hexdigest()
        auth = [("u", self.user), ("t", token), ("s", salt), ("v", API_VERSION), ("c", CLIENT), ("f", "json")]
        data = request_json("GET", build_url(self.url, f"/rest/{endpoint}", auth + (params or [])), once=once)
        body: dict[str, Any] = (data or {}).get("subsonic-response", {})
        if body.get("status") != "ok":
            error = body.get("error", {})
            raise SubsonicError(f"Subsonic {endpoint} failed: {error.get('message', 'unknown error')}")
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

    def read_playlist(self, playlist_id: str) -> RemotePlaylist:
        """Every song of a playlist (the API has no pages: one answer holds them all)."""
        body = self.call("getPlaylist", [("id", playlist_id)]).get("playlist")
        if body is None:
            raise MusicctlError("Subsonic getPlaylist returned no playlist.")
        songs = body.get("entry", [])
        items = [
            RemoteItem(
                str(s["id"]),
                s.get("title", ""),
                s.get("artist", ""),
                s.get("duration", 0),
                path=s.get("path", ""),
            )
            for s in songs
        ]
        return RemotePlaylist(playlist_id, items, max(0, body.get("songCount", 0) - len(songs)))

    def existing_songs(self, ids: set[str], playlist_id: str) -> set[str]:
        """Those `ids` the server still has; only songs not already in the playlist cost a request."""
        listed = {i.id for i in self.read_playlist(playlist_id).items} if playlist_id else set()
        return {i for i in ids if i in listed or self._has_song(i)}

    def _has_song(self, song_id: str) -> bool:
        try:
            self.call("getSong", [("id", song_id)])
        except SubsonicError:
            return False
        return True

    def replace_playlist(self, name: str, playlist_id: str, song_ids: list[str]) -> str:
        """
        Make the playlist (created when `playlist_id` is empty) contain exactly `song_ids`. Returns its id.

        Ids are sent in chunks: form POST would need the optional `formPost` extension. Servers older than API
        1.14 do not return the new playlist.
        """
        chunks = [list(c) for c in batched(song_ids, IDS_PER_REQUEST)] or [[]]
        target = ("playlistId", playlist_id) if playlist_id else ("name", name)
        body = self.call(
            "createPlaylist", [target, *(("songId", s) for s in chunks[0])], once=not playlist_id
        )
        new_id = playlist_id or body.get("playlist", {}).get("id") or self.playlist_ids().get(name, "")
        for chunk in chunks[1:]:
            songs = [("songIdToAdd", song) for song in chunk]
            self.call("updatePlaylist", [("playlistId", str(new_id)), *songs], once=True)
        return str(new_id)


class SubsonicSink:
    """Replaces each server playlist's songs with the local order (opt-in)."""

    name = "subsonic"
    description = "Subsonic/Navidrome server playlists (API push)"

    def _client(self, cfg: MusicConfig) -> SubsonicClient:
        opts = options(cfg, "subsonic")
        if not opts.get("url") or not opts.get("user"):
            raise SettingError("sinks.subsonic.url", "is needed, and user beside it.")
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
            complete = all([self._push(client, cache, cfg, name, existing) for name in names])
            cache.save()
        except MusicctlError as exc:
            log.warning("%s", exc)
            return False
        return complete

    def _push(
        self, client: SubsonicClient, cache: IdCache, cfg: MusicConfig, name: str, existing: dict[str, str]
    ) -> bool:
        entries = M3U.read(cfg.playlists_dir / f"{name}.m3u8")
        playlist_id = linked_playlist(cfg.state_dir, self.name, name, existing)
        ids = cache.match(entries, client.find_song, lambda i: client.existing_songs(i, playlist_id))
        song_ids = [ids[e.filename] for e in entries if e.filename in ids]
        missing = len(entries) - len(song_ids)
        push_started(cfg.state_dir, self.name, name)
        pushed = client.replace_playlist(name, playlist_id, song_ids)
        push_finished(cfg.state_dir, self.name, name, ids, lambda: client.read_playlist(pushed))
        if missing:
            log.warning("Subsonic: %s of '%s' not on the server (rescan it?)", count(missing, "song"), name)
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
                client.call("deletePlaylist", [("id", playlist_id)])
        except MusicctlError as exc:
            log.warning("%s", exc)


SINK = SubsonicSink()
SINKS.register("subsonic", SINK)
REMOTES.register("subsonic", SINK)

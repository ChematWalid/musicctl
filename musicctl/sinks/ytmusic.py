"""YouTube Music sink (opt-in): push changed playlists to your account, e.g. for Metrolist."""

from __future__ import annotations

import logging

from ..core.config import MusicConfig
from ..core.models import PlaylistEntry
from ..errors import MusicctlError
from ..formats.m3u import M3U
from ..remotes import REMOTES, RemotePlaylist
from ..services.ytmusic import PushState, known_video_ids, push_playlist, read_playlist
from ..ui.plural import count
from .base import SINKS, options

log = logging.getLogger("musicctl")


class YouTubeMusicSink:
    """`[sinks.ytmusic] enabled = true, playlists = [...], privacy = "PRIVATE"`."""

    name = "ytmusic"
    description = "YouTube Music account playlists (Metrolist, YT Music apps)"

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Off by default: pushing changes an online account."""
        return False

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """No per-write work: pushing happens once per command in `refresh`."""

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Push each in-scope playlist; False on errors or tracks not found on YouTube Music."""
        opts = options(cfg, "ytmusic")
        wanted = opts.get("playlists")
        names = [p for p in playlists if not wanted or p in wanted]
        if dry_run or not names:
            return False
        complete = True
        for name in names:
            try:
                pushed, missing = push_playlist(
                    cfg,
                    name,
                    M3U.read(cfg.playlists_dir / f"{name}.m3u8"),
                    str(opts.get("privacy", "PRIVATE")),
                )
            except MusicctlError as exc:
                log.warning("%s", exc)
                return False
            if missing:
                log.warning("YouTube Music: %s of '%s' not found", count(missing, "song"), name)
            complete = complete and missing == 0
            log.info("YouTube Music: pushed '%s' (%s)", name, count(pushed, "song"))
        return complete

    def fetch(self, cfg: MusicConfig, name: str, remote_id: str = "") -> RemotePlaylist:
        """Read the playlist pushed as `name`, or the one of that title in your library."""
        return read_playlist(cfg, name, PushState(cfg.state_dir).playlists.get(name, remote_id))

    def known_ids(self, cfg: MusicConfig) -> dict[str, str]:
        """Video ids from earlier pushes, pulls and syncs."""
        return known_video_ids(cfg, PushState(cfg.state_dir))

    def remember(self, cfg: MusicConfig, ids: dict[str, str]) -> None:
        """Keep the video ids of pulled tracks for later pushes."""
        state = PushState(cfg.state_dir)
        state.videos.update(ids)
        state.save()

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Remote playlists are kept: deleting from an online account is left to the user."""


SINK = YouTubeMusicSink()
SINKS.register("ytmusic", SINK)
REMOTES.register("ytmusic", SINK)

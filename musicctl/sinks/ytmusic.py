"""YouTube Music sink (opt-in): push changed playlists to your account, e.g. for Metrolist."""

from __future__ import annotations

import logging

from ..core.config import MusicConfig
from ..core.models import PlaylistEntry
from ..errors import MusicctlError
from ..formats.m3u import M3U
from ..remotes import REMOTES, RemotePlaylist
from ..services.ytm_push import push_playlist
from ..services.ytmusic import PRIVACY_CHOICES, PushState, known_video_ids, read_playlist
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
        """Push each in-scope playlist; False on errors or songs that were left out."""
        opts = options(cfg, "ytmusic")
        wanted = opts.get("playlists")
        names = [p for p in playlists if not wanted or p in wanted]
        if dry_run or not names:
            return False
        complete = True
        for name in names:
            try:
                done = push_playlist(
                    cfg,
                    name,
                    M3U.read(cfg.playlists_dir / f"{name}.m3u8"),
                    str(opts.get("privacy", PRIVACY_CHOICES[0])),
                )
            except MusicctlError as exc:
                log.warning("%s", exc)
                return False
            for song in done.missing:
                log.warning("YouTube Music: '%s' of '%s' was left out: %s", song.label, name, song.problem)
            complete = complete and not done.missing
            log.info(
                "YouTube Music: pushed '%s' (%s)", name, count(len(done.songs) - len(done.missing), "song")
            )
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
        for file, video_id in ids.items():
            state.note(file, video_id, "sync")
        state.save()

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Remote playlists are kept: deleting from an online account is left to the user."""


SINK = YouTubeMusicSink()
SINKS.register("ytmusic", SINK)
REMOTES.register("ytmusic", SINK)

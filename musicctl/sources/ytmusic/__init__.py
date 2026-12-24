"""
YouTube Music source: mirror your library playlists (needs `musicctl auth ytmusic`) or any
public playlist into the local library.

Config: `[ytmusic] playlists = ["library", "PL...", "https://music.youtube.com/playlist?list=..."]`.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from ...core.config import MusicConfig
from ...core.progress import StepProgress, no_progress
from ...download.patience import YouTubeRefusesError, patient
from ...download.same_song import last_line
from ...download.spotdl_env import run_json_helper
from ...download.ytdlp import download_via_ytdlp
from ...errors import DownloadError
from ...helpers import HELPERS_DIR
from ...services.ytmusic import auth_file, login_in_use
from ..base import SOURCES, FetchRequest, RemoteTrack

log = logging.getLogger("musicctl")


class YouTubeMusicSource:
    """Pulls playlists through ytmusicapi and downloads tracks with yt-dlp."""

    name = "ytmusic"

    def configured(self, cfg: MusicConfig) -> bool:
        """True when `[ytmusic] playlists` is set."""
        return bool(cfg.section("ytmusic").get("playlists"))

    def fetch(self, cfg: MusicConfig, request: FetchRequest, workdir: Path) -> list[RemoteTrack]:
        """
        Tracks of the requested (or configured) playlists; `library` requires authentication.

        Without any, it is the library of who is logged in, as with Spotify.
        """
        auth = auth_file(cfg)
        followed = [str(p) for p in cfg.section("ytmusic").get("playlists", [])]
        selectors = list(request.queries) or followed or ["library"]
        if "library" in selectors and not auth.is_file():
            log.error(
                "Your YouTube Music library is left out: you are not logged in.",
                extra={"action": "login_ytmusic"},
            )
            selectors.remove("library")
            request.failed.append("library")
        if not selectors:
            return []
        with login_in_use(cfg):
            songs: list[dict[str, Any]] = run_json_helper(
                HELPERS_DIR / "ytm_playlists.py",
                str(auth) if auth.is_file() else "",
                json.dumps(selectors),
                what="Fetching YouTube Music playlists",
            )
        return request.tracks(songs)

    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: StepProgress = no_progress
    ) -> list[Path]:
        """yt-dlp each track, named `Artists - Title` so later syncs match it."""
        paths: list[Path] = []
        with patient():
            for idx, track in enumerate(tracks, start=1):
                progress(idx - 1, len(tracks), f"Downloading {track.expected_stem}")
                try:
                    result = download_via_ytdlp(
                        track.url, cfg, artist=", ".join(track.artists), title=track.title
                    )
                except YouTubeRefusesError:
                    track.trouble.later = True
                    continue
                except DownloadError as exc:
                    track.trouble.why = last_line(exc)
                    log.debug("yt-dlp failed for %s: %s", track.expected_stem, exc)
                    continue
                paths.append(result.path)
        progress(len(tracks), len(tracks), "Downloads finished")
        return paths


SOURCES.register("ytmusic", YouTubeMusicSource())

"""Spotify source: public playlists via spotapi, everything else and downloads via spotDL."""

from __future__ import annotations

from pathlib import Path

from ...core.config import MusicConfig
from ...core.progress import StepProgress, no_progress
from ...download.spotdl_env import find_spotdl
from ..base import SOURCES, FetchRequest, RemoteTrack
from .download import download_tracks
from .fetch import fetch_all


class SpotifySource:
    """Mirrors Spotify playlists configured under `[spotify]`."""

    name = "spotify"

    def configured(self, cfg: MusicConfig) -> bool:
        """True when `[spotify] queries` is set."""
        return bool(cfg.section("spotify").get("queries"))

    def fetch(self, cfg: MusicConfig, request: FetchRequest, workdir: Path) -> list[RemoteTrack]:
        """All track occurrences of the configured/requested playlists."""
        return fetch_all(find_spotdl(), cfg, request, workdir)

    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: StepProgress = no_progress
    ) -> list[Path]:
        """Download missing tracks with spotDL."""
        return download_tracks(find_spotdl(), cfg, tracks, workdir, progress)


SOURCES.register("spotify", SpotifySource())

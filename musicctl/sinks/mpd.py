"""MPD playlists (`.m3u` relative to the music directory) + `rmpc update`."""

from __future__ import annotations

import logging
import subprocess

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.models import PlaylistEntry
from ..formats.m3u import M3U
from ..platform.files import remove
from ..platform.programs import find_program
from .base import SINKS

log = logging.getLogger("musicctl")


class MPDSink:
    """Writes `<mpd_playlists_dir>/<name>.m3u` with paths relative to `Tracks/`."""

    name = "mpd"
    description = "MPD playlists (.m3u files in a folder of their own) + rmpc update"

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Enabled whenever `sync.mpd_playlists_dir` is configured."""
        return cfg.mpd_playlists_dir is not None

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """
        Write the MPD copy of `playlist`.

        A leading "#" would make the line a comment; MPD also accepts absolute paths.
        """
        if cfg.mpd_playlists_dir is None or dry_run:
            return
        paths = [str(cfg.tracks_dir / f) if (f := e.filename).startswith("#") else f for e in entries]
        mpd_entries = [PlaylistEntry(e.duration, e.label, p) for e, p in zip(entries, paths, strict=True)]
        atomic_write_text(cfg.mpd_playlists_dir / f"{playlist}.m3u", M3U.dumps(mpd_entries))

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete `<mpd_playlists_dir>/<playlist>.m3u`."""
        if cfg.mpd_playlists_dir is not None and not dry_run:
            remove(cfg.mpd_playlists_dir / f"{playlist}.m3u", missing_ok=True)

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Run `rmpc update` so MPD rescans; False if rmpc is missing or fails."""
        rmpc_bin = find_program("rmpc")
        if dry_run or cfg.mpd_playlists_dir is None or not rmpc_bin:
            return False
        proc = subprocess.run([rmpc_bin, "update"], capture_output=True, encoding="utf-8", check=False)
        if proc.returncode != 0:
            log.warning("rmpc update failed: %s", proc.stderr.strip())
        return proc.returncode == 0


SINKS.register("mpd", MPDSink())

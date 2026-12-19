"""
Device folder for phones/players synced with Syncthing (or any copy tool).

Layout: `<dir>/Tracks/<audio>` (original files, hardlinked when possible) and
`<dir>/<playlist>.m3u8` with relative `Tracks/...` paths, which Android players
(Poweramp, Musicolet, Gonemad...) read after a media scan.
"""

from __future__ import annotations

import logging
from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text, link_or_copy
from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS
from ..formats.m3u import M3U
from .base import SINKS, options

log = logging.getLogger("musicctl")


class DeviceSink:
    """`[sinks.device] dir = "~/Sync/Phone/Music"`, optional `playlists = ["Liked", ...]` (opt-in)."""

    name = "device"
    description = "Phone/device folder with original audio + relative .m3u8 (Syncthing)"

    def _dir(self, cfg: MusicConfig) -> Path | None:
        raw = options(cfg, "device").get("dir")
        return Path(str(raw)).expanduser() if raw else None

    def _in_scope(self, cfg: MusicConfig, playlist: str) -> bool:
        wanted = options(cfg, "device").get("playlists")
        return not wanted or playlist in [str(p) for p in wanted]

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Off by default; needs `dir`."""
        return False

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """Copy missing audio into `<dir>/Tracks` and write the relative playlist."""
        root = self._dir(cfg)
        if root is None or dry_run or not self._in_scope(cfg, playlist):
            return
        tracks = root / "Tracks"
        for e in entries:
            src = cfg.tracks_dir / e.filename
            if src.is_file() and not (tracks / e.filename).exists():
                link_or_copy(src, tracks / e.filename)
        device_entries = [PlaylistEntry(e.duration, e.label, f"Tracks/{e.filename}") for e in entries]
        atomic_write_text(root / f"{playlist}.m3u8", M3U.dumps(device_entries))

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Delete device audio no device playlist references any more."""
        root = self._dir(cfg)
        if root is None or dry_run:
            return False
        if (root / "Tracks").resolve() == cfg.tracks_dir:
            log.error("[sinks.device] dir is the library itself (%s); choose another folder.", root)
            return False
        referenced = {e.filename for pl in root.glob("*.m3u8") for e in M3U.read(pl)}
        tracks = root / "Tracks"
        for path in tracks.iterdir() if tracks.is_dir() else []:
            if path.suffix.lower() in AUDIO_EXTENSIONS and path.name not in referenced:
                log.info("Removing %s from device folder (no longer in any playlist)", path.name)
                path.unlink()
        return True

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete the device playlist (its audio is pruned on the next refresh)."""
        root = self._dir(cfg)
        if root is not None and not dry_run:
            (root / f"{playlist}.m3u8").unlink(missing_ok=True)


SINKS.register("device", DeviceSink())

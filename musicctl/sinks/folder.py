"""Folder export: every playlist written in a chosen format to a directory (VLC, mpv, Strawberry, Nuclear...)."""

from __future__ import annotations

from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text, relative_path
from ..core.models import PlaylistEntry
from ..formats.base import FORMATS, PlaylistFormat, TrackRef
from ..platform.files import remove
from .base import SINKS, options, without_folder

DEFAULT_FORMAT = "xspf"
ABSOLUTE = True
"""Whether the files name songs by their whole path when nothing else is set."""


class FolderSink:
    """`[sinks.folder] dir = "...", format = "xspf", absolute = true` (opt-in)."""

    name = "folder"
    description = "Playlist files in another format/folder (VLC, mpv, Strawberry, Nuclear...)"

    def _settings(self, cfg: MusicConfig) -> tuple[Path | None, PlaylistFormat, bool]:
        opts = options(cfg, "folder")
        raw_dir = opts.get("dir")
        directory = Path(str(raw_dir)).expanduser() if raw_dir else None
        return (
            directory,
            FORMATS.get(str(opts.get("format", DEFAULT_FORMAT))),
            bool(opts.get("absolute", ABSOLUTE)),
        )

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Off by default; needs `dir`."""
        return False

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """Write `<dir>/<playlist><ext>`."""
        directory, fmt, absolute = self._settings(cfg)
        if directory is None or dry_run:
            return
        target = directory / f"{playlist}{fmt.extensions[0]}"
        tracks = []
        for e in entries:
            path = (cfg.playlists_dir / e.path_str).resolve()
            location = str(path) if absolute else relative_path(path, target.parent)
            tracks.append(TrackRef.from_label(e.label, location, e.duration))
        atomic_write_text(target, fmt.render(playlist, tracks))

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Players re-read files themselves; True when a directory is configured."""
        if dry_run:
            return False
        return self._settings(cfg)[0] is not None or without_folder(self.name)

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete the exported file."""
        directory, fmt, _ = self._settings(cfg)
        if directory is not None and not dry_run:
            remove(directory / f"{playlist}{fmt.extensions[0]}", missing_ok=True)


SINKS.register("folder", FolderSink())

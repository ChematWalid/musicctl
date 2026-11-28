"""The canonical playlist store: `Playlists/<name>.m3u8` plus a folder of links per playlist."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from pathlib import Path

from ..errors import PlaylistNotFoundError
from ..formats.base import PlaylistCodec
from ..formats.m3u import M3U
from .config import MusicConfig
from .fsutil import LINK_MODES, atomic_write_text, ensure_link
from .models import PlaylistEntry, TrackResult
from .naming import sanitize_filename

PLAYLIST_FALLBACK_NAME = "Unnamed Playlist"

Exporter = Callable[[str, list[PlaylistEntry], bool], None]
"""Called as `exporter(playlist_name, entries, dry_run)` after every index write."""


class PlaylistStore:
    """
    Reads and writes canonical playlists and keeps their link folders consistent.

    The store knows nothing about players: every write is forwarded to `exporters`
    (wired to the enabled sinks by `musicctl.app.open_store`).
    """

    def __init__(
        self,
        cfg: MusicConfig,
        codec: PlaylistCodec = M3U,
        exporters: Sequence[Exporter] = (),
    ) -> None:
        self.cfg = cfg
        self.codec = codec
        self.exporters = tuple(exporters)

    @property
    def root(self) -> Path:
        """Directory holding the `.m3u8` files and link folders."""
        return self.cfg.playlists_dir

    def resolve(self, raw_name: str) -> str:
        """Existing playlist name matched case-insensitively, else the sanitised new name."""
        safe = sanitize_filename(raw_name, PLAYLIST_FALLBACK_NAME)
        if self.index_path(safe).is_file():
            return safe
        if self.root.is_dir():
            target = safe.casefold()
            for path in self.root.glob("*.m3u8"):
                if path.stem.casefold() == target:
                    return path.stem
        return safe

    def index_path(self, name: str) -> Path:
        """Path of the canonical `.m3u8` for an already-resolved `name`."""
        return self.root / f"{name}.m3u8"

    def folder(self, name: str) -> Path:
        """Link folder for an already-resolved `name`."""
        return self.root / name

    def exists(self, name: str) -> bool:
        """Whether the resolved playlist has an index file."""
        return self.index_path(name).is_file()

    def names(self) -> list[str]:
        """All playlist names, sorted by file path."""
        if not self.root.is_dir():
            return []
        return [p.stem for p in sorted(self.root.glob("*.m3u8"))]

    def load(self, name: str) -> list[PlaylistEntry]:
        """Entries of a resolved playlist (empty if it does not exist)."""
        return self.codec.read(self.index_path(name))

    def load_required(self, name: str, what: str = "Playlist") -> list[PlaylistEntry]:
        """Entries of a resolved playlist; raises `PlaylistNotFoundError` if missing."""
        path = self.index_path(name)
        if not path.is_file():
            raise PlaylistNotFoundError(f"{what} not found: {path}")
        return self.codec.read(path)

    def entry_for(self, track: TrackResult) -> PlaylistEntry:
        """Playlist entry for `track`, with its path relative to the playlists root."""
        return PlaylistEntry(track.duration, track.label, os.path.relpath(track.path, self.root))

    def write(self, name: str, entries: list[PlaylistEntry], dry_run: bool = False) -> None:
        """Write the index file and forward the new contents to every exporter."""
        if not dry_run:
            atomic_write_text(self.index_path(name), self.codec.dumps(entries))
        for export in self.exporters:
            export(name, entries, dry_run)

    def link(self, track_path: Path, name: str, dry_run: bool = False) -> None:
        """Ensure the playlist folder links to `track_path`."""
        ensure_link(track_path, self.folder(name) / track_path.name, self.cfg.link_mode, dry_run=dry_run)

    def unlink(self, filename: str, name: str) -> None:
        """Remove `filename` from the playlist folder if present."""
        link = self.folder(name) / filename
        if link.exists() or link.is_symlink():
            link.unlink()

    def save(self, name: str, entries: list[PlaylistEntry], dry_run: bool = False) -> None:
        """Make the folder links match `entries` exactly, then `write` the playlist."""
        if not dry_run and self.cfg.link_mode in LINK_MODES:
            folder = self.folder(name)
            desired = {e.filename for e in entries}
            folder.mkdir(parents=True, exist_ok=True)
            for filename in desired:
                src = self.cfg.tracks_dir / filename
                if src.is_file():
                    ensure_link(src, folder / filename, self.cfg.link_mode)
            for existing in folder.iterdir():
                if (existing.is_file() or existing.is_symlink()) and existing.name not in desired:
                    existing.unlink()
        self.write(name, entries, dry_run=dry_run)

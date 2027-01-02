"""The canonical playlist store: `Playlists/<name>.m3u8` plus a folder of links per playlist."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Iterable, Sequence
from copy import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import PlaylistNotFoundError
from ..formats.m3u import M3U, M3UCodec
from ..platform.files import remove, replace
from ..platform.names import same_file
from ..platform.reading import read_if_there
from .config import MusicConfig
from .favourites import rename_favourite, set_favourites
from .fsutil import LINK_MODES, atomic_write_text, ensure_link, is_gone, relative_path, remove_empty
from .manifest import load_manifest
from .models import PlaylistEntry, TrackResult
from .naming import AUDIO_EXTENSIONS, sanitize_filename
from .playlist_covers import PlaylistCovers
from .positions import resolve_insert_index
from .snapshots import Snapshots

log = logging.getLogger("tarab")

PLAYLIST_FALLBACK_NAME = "Unnamed Playlist"
NUMBER = re.compile(r"^\d{3,} - ")
"""What `link_name` puts before a song."""


@dataclass
class LinkStats:
    """Links created/removed by `PlaylistStore.save`."""

    created: int = 0
    removed: int = 0


Exporter = Callable[[str, list[PlaylistEntry], bool], None]
"""Called as `exporter(playlist_name, entries, dry_run)` after every index write."""


class PlaylistStore:
    """
    Reads and writes canonical playlists and keeps their link folders consistent.

    The store knows nothing about players: every write is forwarded to `exporters`
    (wired to the enabled sinks by `tarab.app.open_store`).
    """

    def __init__(
        self,
        cfg: MusicConfig,
        codec: M3UCodec = M3U,
        exporters: Sequence[Exporter] = (),
    ) -> None:
        self.cfg = cfg
        self.codec = codec
        self.exporters = tuple(exporters)
        self._taken: dict[str, Path] | None = None

    def for_one_undo(self) -> PlaylistStore:
        """
        The same store for a run that saves a playlist many times: one `undo` takes back all of it.

        Only as long as nobody else changes the playlist in between: then that can be taken back by itself.
        """
        store = copy(self)
        store._taken = {}
        return store

    @property
    def root(self) -> Path:
        """Directory holding the `.m3u8` files and link folders."""
        return self.cfg.playlists_dir

    def resolve(self, raw_name: str) -> str:
        """
        Existing playlist name matched case-insensitively, else the sanitised new name.

        It looks into the list of names, since `is_file` does not tell the case where the disk ignores it.
        """
        safe = sanitize_filename(raw_name, PLAYLIST_FALLBACK_NAME)
        names = self.names()
        if safe in names:
            return safe
        return next((name for name in names if name.casefold() == safe.casefold()), safe)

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

    def load_required(self, name: str) -> list[PlaylistEntry]:
        """Entries of a resolved playlist; raises `PlaylistNotFoundError` if missing."""
        if (text := read_if_there(self.index_path(name))) is None:
            raise PlaylistNotFoundError(f"There is no playlist {name!r}.")
        return self.codec.loads(text)

    def entry_for(self, track: TrackResult) -> PlaylistEntry:
        """Playlist entry for `track`, with its path relative to the playlists root."""
        return PlaylistEntry(track.duration, track.label, self.entry_for_path(track.path))

    def entry_for_path(self, path: Path) -> str:
        """`path` as written in a playlist file (relative to the playlists root)."""
        return relative_path(path, self.root)

    def write(self, name: str, entries: list[PlaylistEntry], dry_run: bool = False) -> None:
        """Write the index file if it changes (snapshotting the old contents for undo) and notify exporters."""
        if not dry_run:
            path = self.index_path(name)
            new_text = self.codec.dumps(entries)
            old_text = self._text(name)
            if old_text != new_text:
                self._snapshot(name, old_text)
                atomic_write_text(path, new_text, lasting=True)
        self.export(name, entries, dry_run)

    def export(self, name: str, entries: list[PlaylistEntry], dry_run: bool = False) -> None:
        """Notify the exporters of a playlist's contents."""
        for export in self.exporters:
            export(name, entries, dry_run)

    def _text(self, name: str) -> str:
        """Contents of the index file; "" only when there is none, which it also means in a snapshot."""
        text = read_if_there(self.index_path(name))
        return "" if text is None else text or self.codec.dumps([])

    def insert_pins(self, entries: list[PlaylistEntry], pins: list[dict[str, Any]]) -> None:
        """Insert `pins` in order at their recorded positions, unless listed already or without a file."""
        for pin in pins:
            filename = pin.get("file")
            if not filename:
                continue
            path = self.cfg.tracks_dir / filename
            if is_gone(path) or any(e.filename == filename for e in entries):
                continue
            try:
                idx = resolve_insert_index(pin.get("position", "end"), len(entries))
            except ValueError:
                idx = len(entries)
            label = str(pin.get("title") or path.stem)
            entries.insert(
                idx, PlaylistEntry(int(pin.get("duration") or 0), label, self.entry_for_path(path))
            )

    def _snapshot(self, name: str, text: str) -> Path:
        state_dir = self.cfg.state_dir
        snapshots = Snapshots(state_dir)
        if self._taken and (last := self._taken.get(name)) and last in snapshots.list(name)[-1:]:
            return last
        taken = snapshots.take(name, text, load_manifest(state_dir).get(name, []))
        if self._taken is not None:
            self._taken[name] = taken
        return taken

    def link_name(self, filename: str, position: int, total: int) -> str:
        """Name of the link for the `position`-th (1-based) of `total` entries (numbered if configured)."""
        if not self.cfg.playlist_numbering:
            return filename
        pad = max(3, len(str(total)))
        return f"{position:0{pad}d} - {filename}"

    def from_here(self, entries: Iterable[PlaylistEntry]) -> list[PlaylistEntry]:
        """`entries` with the paths that lead to `Tracks/` now, for those written when it was elsewhere."""
        return [
            e
            if "://" in e.path_str
            else PlaylistEntry(e.duration, e.label, self.entry_for_path(self.cfg.tracks_dir / e.filename))
            for e in entries
        ]

    def save(
        self, name: str, entries: list[PlaylistEntry], dry_run: bool = False, prune: bool = True
    ) -> LinkStats:
        """
        Make the playlist folder link every entry, then `write` the playlist.

        Args:
            prune: Also delete links to songs that are no longer in `entries`.

        Returns:
            How many links were created and removed.
        """
        stats = LinkStats() if dry_run else self.link(name, entries, prune)
        self.write(name, entries, dry_run=dry_run)
        return stats

    def link(self, name: str, entries: list[PlaylistEntry], prune: bool = True) -> LinkStats:
        """Make the playlist folder link every entry, see `save`."""
        stats = LinkStats()
        if self.cfg.link_mode in LINK_MODES:
            folder = self.folder(name)
            folder.mkdir(parents=True, exist_ok=True)
            desired: set[str] = set()
            for pos, entry in enumerate(entries, start=1):
                src = self.cfg.tracks_dir / entry.filename
                if is_gone(src):
                    continue
                link = folder / self.link_name(entry.filename, pos, len(entries))
                desired.add(same_file(link.name))
                if not src.is_file():
                    continue
                existed = link.exists() or link.is_symlink()
                made = ensure_link(src, link, self.cfg.link_mode)
                stats.created += made and not existed
            listed = {same_file(entry.filename) for entry in entries}
            for existing in self.links(name):
                if same_file(existing.name) not in desired and (prune or self._leads_to(existing, listed)):
                    remove(existing)
                    stats.removed += 1
        return stats

    @staticmethod
    def _leads_to(link: Path, listed: set[str]) -> bool:
        """Whether `link` is one of the songs that are `listed`, with the number of another place or with none."""
        return same_file(NUMBER.sub("", link.name)) in listed

    def links(self, name: str) -> list[Path]:
        """What in the folder of a playlist only leads to songs, so that nothing is lost with it."""
        folder = self.folder(name)
        files = list(folder.iterdir()) if folder.is_dir() else []
        return [file for file in files if file.suffix.lower() in AUDIO_EXTENSIONS and self._is_link(file)]

    def _is_link(self, file: Path) -> bool:
        """
        Whether `file` is another name of a song, and not one of the user or the last copy of a song.

        One that has no other name counts too when `Tracks/` has a song called so: a change of the tags can leave
        the file from before.
        """
        if file.is_symlink():
            return True
        names = {file.name, NUMBER.sub("", file.name)}
        return file.is_file() and (
            file.stat().st_nlink > 1 or any((self.cfg.tracks_dir / name).is_file() for name in names)
        )

    def delete(self, name: str, dry_run: bool = False) -> None:
        """
        Delete a playlist's index file and links (snapshotted, so `undo` restores it). Other files stay.

        The covers and favourites come first: when one of those files is damaged, nothing has changed yet.
        """
        if dry_run:
            return
        covers = PlaylistCovers(self.cfg.state_dir)
        set_favourites(self.cfg.state_dir, [name], False)
        if self.exists(name):
            covers.leave(name, self._snapshot(name, self._text(name)))
        folder = self.folder(name)
        for link in self.links(name):
            remove(link)
        if not remove_empty(folder):
            left = ", ".join(sorted(file.name for file in folder.iterdir()))
            log.warning("%s stays, since it has files that are only there: %s", folder, left)
        remove(self.index_path(name), missing_ok=True)

    def rename(self, old: str, new: str, leave: Collection[str] = ()) -> None:
        """
        Rename a playlist's index file, link folder and snapshots (see `Snapshots.rename` for `leave`).

        The caller makes sure that `new` is free, and moves what else is stored under the name. The covers and
        favourites come first: when one of those files is damaged, nothing has changed yet.
        """
        state_dir = self.cfg.state_dir
        PlaylistCovers(state_dir).rename(old, new)
        rename_favourite(state_dir, old, new)
        pins = load_manifest(state_dir).get(old, [])
        Snapshots(state_dir).rename(old, new, self._text(old), pins, leave)
        if self.folder(old).is_dir():
            replace(self.folder(old), self.folder(new))
        replace(self.index_path(old), self.index_path(new))

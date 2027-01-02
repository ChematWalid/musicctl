"""Choosing a picture for playlists, and giving it back to one that was deleted."""

from __future__ import annotations

from collections.abc import Iterable

from ..core.fsutil import file_named
from ..core.pictures import MAX_IMAGE_BYTES
from ..core.playlist_covers import PlaylistCovers
from ..core.snapshots import Snapshots
from ..core.store import PlaylistStore
from ..errors import UsageError
from ..platform.reading import read_part
from ..services.upright import showable
from .playlists import existing


def read_picture(file: str) -> bytes:
    """The picture `file` as it is kept, see `showable`. Raises `UsageError` if it is none that can be a cover."""
    path = file_named(file)
    if path is None:
        raise UsageError(f"There is no file {file}.")
    data, (size, _time) = read_part(path.resolve(), 0, MAX_IMAGE_BYTES)
    if size > MAX_IMAGE_BYTES:
        raise UsageError(f"{path.name} is too large: at most {MAX_IMAGE_BYTES // 1024**2} MB.")
    return showable(data, path.name)


def choose(store: PlaylistStore, raw_names: Iterable[str], file: str, dry_run: bool = False) -> list[str]:
    """
    Make a copy of the picture `file` the cover of playlists; returns their names.

    Raises:
        PlaylistNotFoundError: If one does not exist (then nothing changes).
        UsageError: If the file is no picture.
        ProgramMissingError: If it has to be made smaller or turned, and there is no ffmpeg.
    """
    names, data = existing(store, raw_names), read_picture(file)
    if not dry_run:
        PlaylistCovers(store.cfg.state_dir).choose(names, data)
    return names


def clear(store: PlaylistStore, raw_names: Iterable[str], dry_run: bool = False) -> list[str]:
    """Let the songs of playlists stand for them again; returns their names. Raises `PlaylistNotFoundError`."""
    names = existing(store, raw_names)
    if not dry_run:
        PlaylistCovers(store.cfg.state_dir).clear(names)
    return names


def bring_back(store: PlaylistStore, snaps: Snapshots, name: str, dry_run: bool) -> None:
    """Before `name` is restored: if it was deleted, it gets the picture that it had then."""
    if not dry_run and not store.exists(name) and (taken := snaps.list(name)):
        PlaylistCovers(store.cfg.state_dir).come_back(name, taken[-1])


def told(store: PlaylistStore, names: Iterable[str]) -> list[dict[str, str | None]]:
    """The playlists `names` with the files of their pictures."""
    covers = PlaylistCovers(store.cfg.state_dir)
    return [{"playlist": name, "cover": covers.told(name)} for name in names]

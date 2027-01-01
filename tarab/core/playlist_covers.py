"""
The pictures that the user chose for playlists: `playlist_covers.json` in the state directory, and the folder beside it.

Everything that shows a playlist asks `PlaylistCovers.of`. When there is none, the covers of its first songs stand for
it, see `playlist_info.py`. Nothing of this reaches the source of a playlist.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from pathlib import Path

from ..platform.files import remove
from ..platform.reading import read_json_if_there
from .damaged import DamagedFileError
from .fsutil import atomic_write_bytes, atomic_write_text
from .pictures import SUFFIXES, image_suffix
from .snapshots import Snapshots

FILENAME = "playlist_covers.json"
FOLDER = "playlist_covers"
HOLDS = "which pictures you chose for your playlists"
LOST = "Each playlist shows the covers of its songs then, until you choose its picture again."
IMAGE = re.compile(rf"[0-9a-f]{{64}}(?:{'|'.join(map(re.escape, SUFFIXES))})")
"""What a copy is called: by its content, so that two playlists with one picture share it."""


def image_name(data: bytes) -> str:
    """What the copy of a picture is called."""
    return hashlib.sha256(data).hexdigest() + image_suffix(data)


def checked_images(data: object) -> dict[str, str]:
    """`data` as names of playlists with their pictures. Raises `ValueError`, also for a file somewhere else."""
    if not isinstance(data, dict) or not all(
        isinstance(image, str) and IMAGE.fullmatch(image) for image in data.values()
    ):
        raise ValueError("it is no list of playlists with their pictures")
    return data


def covers_path(state_dir: Path) -> Path:
    """Where it is noted which playlist has which picture."""
    return state_dir / FILENAME


def load_images(state_dir: Path) -> dict[str, str]:
    """Playlist -> name of its picture. Raises `DamagedFileError`: it is not taken for an empty one."""
    path = covers_path(state_dir)
    try:
        return checked_images(read_json_if_there(path, {}))
    except ValueError as exc:
        raise DamagedFileError(path, HOLDS, LOST, exc) from exc


class PlaylistCovers:
    """Who changes them holds the lock of the library."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.folder = state_dir / FOLDER
        self.images = load_images(state_dir)

    def of(self, playlist: str) -> Path | None:
        """The picture of its own that `playlist` has; None without one, also when the file is gone."""
        image = self.images.get(playlist)
        path = self.folder / image if image else None
        return path if path and path.is_file() else None

    def told(self, playlist: str) -> str | None:
        """The same as a text, for the data that programs get."""
        path = self.of(playlist)
        return str(path) if path else None

    def choose(self, playlists: Iterable[str], data: bytes) -> None:
        """Keep a copy of the picture `data` for `playlists`, in place of those that they had."""
        image = image_name(data)
        self.folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        atomic_write_bytes(self.folder / image, data, 0o600, lasting=True)
        self._save(self.images | dict.fromkeys(playlists, image))
        self._tidy()

    def clear(self, playlists: Iterable[str]) -> None:
        """`playlists` have no picture of their own any more."""
        gone = set(playlists)
        self._save({name: image for name, image in self.images.items() if name not in gone})
        self._tidy()

    def rename(self, old: str, new: str) -> None:
        """`new` has the picture that `old` had."""
        others = {name: image for name, image in self.images.items() if name not in (old, new)}
        self._save(others | ({new: self.images[old]} if old in self.images else {}))

    def leave(self, playlist: str, snapshot: Path) -> None:
        """`playlist` goes, and its picture waits in the `snapshot` of that for `come_back`."""
        if image := self.images.get(playlist):
            Snapshots(self.state_dir).keep_cover(snapshot, image)
            self._save({name: it for name, it in self.images.items() if name != playlist})

    def come_back(self, playlist: str, snapshot: Path) -> None:
        """`playlist` is there again, with the picture that it had when `snapshot` was taken."""
        image = Snapshots(self.state_dir).cover(snapshot)
        if image and IMAGE.fullmatch(image):
            self._save(self.images | {playlist: image})

    def _save(self, images: dict[str, str]) -> None:
        if images != self.images:
            text = json.dumps(images, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
            atomic_write_text(covers_path(self.state_dir), text, lasting=True)
            self.images = images

    def _tidy(self) -> None:
        """Delete the copies that no playlist has, and none that an undo could bring back."""
        used = {*self.images.values(), *Snapshots(self.state_dir).covers()}
        for path in self.folder.iterdir() if self.folder.is_dir() else ():
            if IMAGE.fullmatch(path.name) and path.name not in used:
                remove(path)

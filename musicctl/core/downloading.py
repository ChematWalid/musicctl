"""
One list of songs is downloaded at a time, and the library stays free for changes meanwhile.

Whoever downloads has the turn from its first download until its songs are in their playlists, so nobody takes one of
them for a song that no playlist uses. The turn always comes before the lock of the library, never inside it.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from typing import IO

from ..platform.files import remove
from .bringing import keep, names_kept
from .copying import place
from .lock import DOWNLOADS_FILENAME, library_lock

PREFIX = ".musicctl-download-"
"""Folders in `Tracks/` with songs that are not finished. Other hidden files there are not of downloads."""


class _Turn:
    def __init__(self, held: ExitStack, state_dir: Path, timeout: float) -> None:
        self._held = held
        self._lock = library_lock(state_dir, timeout=timeout, filename=DOWNLOADS_FILENAME)
        self.taken = False
        self._state_dir = state_dir
        self._names: IO[str] | None = None

    def take(self) -> None:
        if not self.taken:
            self._held.enter_context(self._lock)
            self.taken = True

    def keep(self, name: str) -> None:
        if self._names is None:
            self._names = self._held.enter_context(names_kept(self._state_dir))
        keep(self._names, name)


_turn: ContextVar[_Turn | None] = ContextVar("musicctl_turn", default=None)


@contextmanager
def may_download(state_dir: Path, timeout: float) -> Iterator[None]:
    """
    In here songs can be downloaded: the first one takes the turn, and it ends with the block.

    Raises:
        LibraryBusyError: Where the turn is taken, if somebody else has it for longer than `timeout`.
    """
    outer = _turn.get()
    if outer is not None and outer.taken:
        yield
        return
    with ExitStack() as held:
        token = _turn.set(_Turn(held, state_dir, timeout))
        try:
            yield
        finally:
            _turn.reset(token)


def take_turn() -> None:
    """Wait until nobody else downloads, and keep others from it until the end of `may_download`."""
    if turn := _turn.get():
        turn.take()


def keep_song(name: str) -> None:
    """No sync deletes the song `name` until the end of `may_download`. Say it before the song is copied."""
    if turn := _turn.get():
        turn.keep(name)


@contextmanager
def unfinished(tracks_dir: Path) -> Iterator[Path]:
    """
    A hidden folder in `Tracks/` for songs that are being downloaded. `bring_in` those that are finished.

    What an earlier one left, whose program was killed, is deleted. Only who has the turn can know that it is nobody's.
    """
    take_turn()
    tracks_dir.mkdir(parents=True, exist_ok=True)
    if _turn.get():
        for left in tracks_dir.glob(f"{PREFIX}*"):
            shutil.rmtree(left, ignore_errors=True)
    with tempfile.TemporaryDirectory(prefix=PREFIX, dir=tracks_dir, ignore_cleanup_errors=True) as folder:
        yield Path(folder)


def _move(file: Path, target: Path) -> None:
    """
    Raises `FileExistsError` for a file that is there, also for one that came just now or that a player has open.

    shortcut: on a drive without hard links, a file that comes in the same moment is replaced, when that is seen to happen.

    A new file that another program looks at, such as a virus scanner, may stay in its folder, which goes anyway.
    """
    try:
        os.link(file, target)
    except FileExistsError:
        raise
    except OSError:
        place(file, target)
    else:
        with suppress(OSError):
            remove(file)


def bring_in(song: Path, tracks_dir: Path) -> Path:
    """
    Give the finished `song` its place in the library, with its lyrics.

    A song that has the name already stays, and is the answer.
    """
    target = tracks_dir / song.name
    try:
        _move(song, target)
    except FileExistsError:
        return target
    lyrics = song.with_suffix(".lrc")
    if lyrics.is_file() and not target.with_suffix(".lrc").exists():
        _move(lyrics, target.with_suffix(".lrc"))
    return target

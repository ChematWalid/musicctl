"""
Changing a song so that nobody ever finds half of it: a copy is changed, and then takes its place.

Programs that write tags move the sound inside of the file when the tags need more room. What is cut off then has
lost the song.
"""

from __future__ import annotations

import os
import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from ..errors import MusicctlError, UnusableFileError
from ..platform.files import remove, replace, settle
from .copying import PART, link


@contextmanager
def copy_of(song: Path) -> Iterator[Path]:
    """A copy beside `song`, or beside the file that it leads to. It is gone afterwards, unless it got a name."""
    place = song.resolve()
    copy = place.with_name(f".musicctl-{uuid.uuid4().hex}{place.suffix}{PART}")
    try:
        shutil.copy2(place, copy)
        yield copy
    finally:
        with suppress(OSError):
            remove(copy, missing_ok=True)


def to_drive(copy: Path) -> None:
    """Write `copy` to its drive: after a power cut, the song could have its name and nothing in it."""
    with copy.open("r+b") as file:
        settle(file.fileno())


def links_to(song: Path, playlists: Path) -> list[Path]:
    """The hard links to `song` in the folders of the playlists. They are called like it, after a number or not."""
    about, names = song.stat(), (song.name.casefold(), song.resolve().name.casefold())
    if about.st_nlink < 2 or not playlists.is_dir():
        return []
    return [
        folder / name
        for folder in playlists.iterdir()
        if folder.is_dir()
        for name in os.listdir(folder)
        if name.casefold().endswith(names) and os.path.samestat((folder / name).lstat(), about)
    ]


def link_again(song: Path, links: list[Path]) -> None:
    """Make each of `links` one to what `song` is now."""
    for old in links:
        try:
            link(song.resolve(), old, again=True)
        except OSError as exc:
            raise UnusableFileError(
                f"The tags are written, but {old} is still the file from before: {exc}", old.parent
            ) from exc


@contextmanager
def rewriting(song: Path, playlists: Path) -> Iterator[Path]:
    """
    A copy of `song` to change, which takes its place at the end, also in the folders of `playlists`.

    Hard links elsewhere keep the file as it was. Raises `MusicctlError`; then `song` is as it was.
    """
    try:
        links = links_to(song, playlists)
        with copy_of(song) as copy:
            try:
                yield copy
            except MusicctlError as exc:
                raise MusicctlError(str(exc).replace(copy.name, song.name)) from exc
            to_drive(copy)
            replace(copy, song.resolve())
    except OSError as exc:
        if isinstance(exc, MusicctlError):
            raise
        raise UnusableFileError(f"Cannot write tags to {song.name}: {exc}", song.parent) from exc
    link_again(song, links)

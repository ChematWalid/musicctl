"""
Songs that leave the library without being lost: `<state_dir>/trash/<time>/`, with their lyrics.

Each batch has a list of what belongs to it, written before the first file moves. So a batch that broke off is
known, and can be put back like any other: what is still in the library stays there.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..core.copying import copy, same_content, stands_for
from ..core.fsutil import atomic_write_text
from ..core.naming import AUDIO_EXTENSIONS
from ..errors import MusicctlError
from ..lyrics.files import sidecar, words_path
from ..platform.files import remove, replace
from ..platform.reading import read_json_if_there

log = logging.getLogger("musicctl")

DIRNAME = "trash"
CONTENTS = "contents.json"
STAMP = "%Y%m%dT%H%M%S%fZ"


@dataclass(frozen=True)
class Batch:
    """
    Songs that went together.

    Attributes:
        reason: What removed them, such as `duplicates`.
        playlist: The playlist that went with them ("": none).
        songs: The audio files.
        files: All that belongs to the batch: the songs, and lyrics that no other song has.
    """

    folder: Path
    reason: str
    songs: tuple[str, ...]
    files: tuple[str, ...]
    playlist: str = ""

    @property
    def at(self) -> datetime:
        """When they went."""
        return datetime.strptime(self.folder.name, STAMP).replace(tzinfo=UTC)


@dataclass
class Restored:
    """What came back, and what stays in the trash because the library has another file of that name."""

    back: list[str] = field(default_factory=list)
    taken: list[str] = field(default_factory=list)


def _lyrics(song: Path, leaving: set[str]) -> list[Path]:
    """The lyrics that go along with `song`: not those that a song has too which stays."""
    shared = any(
        other.stem == song.stem and other.suffix.lower() in AUDIO_EXTENSIONS and other.name not in leaving
        for other in song.parent.iterdir()
    )
    return [] if shared else [extra for extra in (sidecar(song), words_path(song)) if extra.is_file()]


def _write_list(batch: Batch) -> None:
    told = {name: value for name, value in asdict(batch).items() if name != "folder"}
    atomic_write_text(batch.folder / CONTENTS, json.dumps(told, ensure_ascii=False, indent=2))


def _carry(source: Path, target: Path) -> None:
    """
    Move a file that is not to be lost. On another drive, the original goes only after its copy was compared.

    Raises:
        OSError: If it cannot be moved. Then it is where it was, and nowhere else.
        MusicctlError: The same, for a copy that is not like the original.
    """
    if source.stat().st_dev == target.parent.stat().st_dev:
        replace(source, target)
        return
    size = copy(source, target)[0]
    if not stands_for(target, size):
        raise MusicctlError(f"The copy of {source} is gone.")
    try:
        remove(source)
    except OSError:
        remove(target)
        raise


def _new_folder(root: Path) -> Path:
    """A folder of its own for a batch of now, also when the clock has not moved on since the last one."""
    root.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    while True:
        folder = root / now.strftime(STAMP)
        try:
            folder.mkdir()
        except FileExistsError:
            now += timedelta(microseconds=1)
        else:
            return folder


def discard(
    state_dir: Path, tracks_dir: Path, songs: Sequence[str], reason: str, playlist: str = ""
) -> tuple[Batch, list[str]]:
    """
    Move `songs` with their lyrics out of the library.

    Returns:
        `(the batch, songs that could not be moved and are still in the library)`.
    """
    leaving = set(songs)
    along: dict[str, str] = {}
    for name in songs:
        for extra in _lyrics(tracks_dir / name, leaving):
            along.setdefault(extra.name, name)
    folder = _new_folder(state_dir / DIRNAME)
    batch = Batch(folder, reason, tuple(songs), (*songs, *along), playlist)
    _write_list(batch)
    failed = []
    for name in songs:
        try:
            for file in (name, *(extra for extra, owner in along.items() if owner == name)):
                _carry(tracks_dir / file, folder / file)
        except (OSError, MusicctlError) as exc:
            log.warning("Could not move %s to the trash: %s", name, exc)
            if (tracks_dir / name).exists():
                failed.append(name)
    return batch, failed


def put_back(batch: Batch, tracks_dir: Path) -> Restored:
    """
    Move the files of `batch` to the library again. It can be repeated when it broke off.

    Raises:
        OSError: If a file cannot be moved; those before it are back.
    """
    done = Restored()
    for name in batch.files:
        kept, target = batch.folder / name, tracks_dir / name
        if not kept.is_file():
            continue
        if not os.path.lexists(target):
            _carry(kept, target)
        elif target.is_file() and same_content(kept, target):
            remove(kept)
        else:
            done.taken.append(name)
            continue
        done.back.append(name)
    if not done.taken:
        remove(batch.folder / CONTENTS, missing_ok=True)
        _drop_if_empty(batch.folder)
    return done


def empty(batch: Batch) -> None:
    """Delete `batch` for good; its list goes last, so that this can be repeated. Raises `OSError`."""
    for name in batch.files:
        remove(batch.folder / name, missing_ok=True)
    remove(batch.folder / CONTENTS, missing_ok=True)
    _drop_if_empty(batch.folder)


def _drop_if_empty(folder: Path) -> None:
    if not any(folder.iterdir()):
        folder.rmdir()


def _read(folder: Path) -> Batch | None:
    """The batch in `folder` (None: it has no list, as before there were any, or one that cannot be read)."""
    try:
        told: dict[str, Any] | None = read_json_if_there(folder / CONTENTS, None)
        if told is None:
            return None
        songs, files = tuple(map(str, told["songs"])), tuple(map(str, told["files"]))
        if any(Path(name).name != name for name in files):
            raise ValueError("it names files outside the trash")
        batch = Batch(folder, str(told["reason"]), songs, files, str(told["playlist"]))
        log.debug("%s is from %s", folder, batch.at)
    except (ValueError, LookupError, TypeError, MusicctlError) as exc:
        log.warning("Leaving %s alone: %s", folder, exc)
        return None
    return batch


def batches(state_dir: Path) -> Iterator[Batch]:
    """The batches that have a list, newest first."""
    root = state_dir / DIRNAME
    folders = (
        sorted((path for path in root.iterdir() if path.is_dir()), reverse=True) if root.is_dir() else []
    )
    return filter(None, map(_read, folders))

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
from dataclasses import replace as replace_fields
from datetime import datetime
from pathlib import Path
from typing import Any

from ..core.copying import copy, same_content, stands_for
from ..core.fsutil import atomic_write_text
from ..core.naming import AUDIO_EXTENSIONS
from ..core.stamps import moment, new_stamp
from ..errors import MusicctlError
from ..lyrics.files import sidecar, words_path
from ..platform.files import remove, replace
from ..platform.reading import read_json_if_there

log = logging.getLogger("musicctl")

DIRNAME = "trash"
CONTENTS = "contents.json"


@dataclass(frozen=True)
class Batch:
    """
    Songs that went together.

    Attributes:
        reason: What removed them, such as `duplicates`.
        playlist: The playlist that went with them ("": none).
        made_on: The day for which that playlist was made, ISO 8601 ("": not known).
        text: That playlist as its file was ("": not known).
        into: The playlist that is being made of it, while it comes back ("": none).
        songs: The audio files.
        files: All that belongs to the batch: the songs, and lyrics that no other song has.
    """

    folder: Path
    reason: str
    songs: tuple[str, ...]
    files: tuple[str, ...]
    playlist: str = ""
    made_on: str = ""
    text: str = ""
    into: str = ""

    @property
    def id(self) -> str:
        """Names it for `find`."""
        return self.folder.name

    @property
    def at(self) -> datetime:
        """When they went."""
        return moment(self.folder.name)


@dataclass
class Restored:
    """What came back, and what stays in the trash because the library has another file of that name."""

    back: list[str] = field(default_factory=list)
    taken: list[str] = field(default_factory=list)


def _stems_that_stay(tracks_dir: Path, leaving: set[str]) -> set[str]:
    """What the songs are called, without the ending, that are not `leaving`."""
    songs = (file for file in tracks_dir.iterdir() if file.suffix.lower() in AUDIO_EXTENSIONS)
    return {song.stem for song in songs if song.name not in leaving}


def _lyrics(song: Path) -> list[Path]:
    return [extra for extra in (sidecar(song), words_path(song)) if extra.is_file()]


def write_list(batch: Batch) -> None:
    """Note what belongs to `batch`. Raises `OSError`."""
    told = {name: value for name, value in asdict(batch).items() if name != "folder"}
    atomic_write_text(batch.folder / CONTENTS, json.dumps(told, ensure_ascii=False, indent=2), lasting=True)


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
    """A folder of its own for a batch of now."""
    root.mkdir(parents=True, exist_ok=True)
    folder = root / new_stamp(path.name for path in root.iterdir())
    folder.mkdir()
    return folder


def discard(
    state_dir: Path,
    tracks_dir: Path,
    songs: Sequence[str],
    reason: str,
    playlist: str = "",
    made_on: str = "",
    text: str = "",
) -> tuple[Batch, list[str]]:
    """
    Move `songs` out of the library, with lyrics that no other song has. The playlist that goes too is noted, see `Batch`.

    Returns:
        `(the batch, songs that could not be moved and are still in the library)`.
    """
    along: dict[str, str] = {}
    shared = _stems_that_stay(tracks_dir, set(songs))
    for name in songs:
        song = tracks_dir / name
        for extra in _lyrics(song) if song.stem not in shared else ():
            along.setdefault(extra.name, name)
    folder = _new_folder(state_dir / DIRNAME)
    batch = Batch(folder, reason, tuple(songs), (*songs, *along), playlist, made_on, text)
    write_list(batch)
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
    done = move_back(batch, tracks_dir)
    close(batch, done)
    return done


def put_back_some(batch: Batch, songs: Sequence[str], tracks_dir: Path) -> None:
    """The same for these `songs` alone, with their lyrics; the others stay in the trash. Raises `OSError`."""
    lyrics = {extra.name for song in songs for extra in _lyrics(batch.folder / song)}
    move_back(replace_fields(batch, files=(*songs, *lyrics.intersection(batch.files))), tracks_dir)
    if not any((batch.folder / name).is_file() for name in batch.files):
        close(batch, Restored())


def move_back(batch: Batch, tracks_dir: Path) -> Restored:
    """The first half of `put_back`: the list stays, so what else belongs to it can still be done. Raises `OSError`."""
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
    return done


def close(batch: Batch, done: Restored) -> None:
    """The second half: the list goes, unless files stay in the trash. Raises `OSError`."""
    if done.taken:
        write_list(replace_fields(batch, into=""))
        return
    remove(batch.folder / CONTENTS, missing_ok=True)
    _drop_if_empty(batch.folder)


def empty(batch: Batch) -> None:
    """Delete `batch` for good; its list goes last, so that this can be repeated. Raises `OSError`."""
    for name in batch.files:
        remove(batch.folder / name, missing_ok=True)
    remove(batch.folder / CONTENTS, missing_ok=True)
    _drop_if_empty(batch.folder)


def songs_in(batch: Batch) -> list[str]:
    """Those of its songs that are still in the trash."""
    return [song for song in batch.songs if (batch.folder / song).is_file()]


def size_of(batch: Batch) -> int:
    """The bytes that `empty` frees."""
    files = (batch.folder / name for name in batch.files)
    return sum(file.stat().st_size for file in files if file.is_file())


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
        batch = Batch(folder, str(told["reason"]), songs, files, **_of_playlist(told))
        log.debug("%s is from %s", folder, batch.at)
    except (ValueError, LookupError, TypeError, MusicctlError) as exc:
        log.warning("Leaving %s alone: %s", folder, exc)
        return None
    return batch


def _of_playlist(told: dict[str, Any]) -> dict[str, str]:
    """What the list tells of a playlist; one of an older musicctl tells less."""
    return {name: str(told.get(name, "")) for name in ("playlist", "made_on", "text", "into")}


def is_there(state_dir: Path, wanted: str) -> bool:
    """Whether the trash has a folder for the batch `wanted`, readable or not."""
    root = state_dir / DIRNAME
    return root.is_dir() and any(path.name == wanted for path in root.iterdir())


def find(state_dir: Path, wanted: str) -> Batch | None:
    """The batch with the id `wanted` (None: there is none, or its list cannot be read)."""
    return _read(state_dir / DIRNAME / wanted) if is_there(state_dir, wanted) else None


def batches(state_dir: Path) -> Iterator[Batch]:
    """The batches that have a list, newest first."""
    root = state_dir / DIRNAME
    folders = (
        sorted((path for path in root.iterdir() if path.is_dir()), reverse=True) if root.is_dir() else []
    )
    return filter(None, map(_read, folders))

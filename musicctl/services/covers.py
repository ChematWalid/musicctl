"""
Embedded cover art as image files, for programs that show it.

`<state_dir>/covers/` holds every different picture once, named by its content, and `index.json`:
which picture a track has, as long as its size and modification time stay the same.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mutagen
from mutagen import MutagenError
from mutagen.flac import Picture
from mutagen.id3 import ID3, ID3NoHeaderError

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_bytes, atomic_write_text
from ..core.lock import library_lock
from ..core.naming import AUDIO_EXTENSIONS
from ..errors import UsageError
from ..platform.files import remove
from ..platform.reading import read_text

log = logging.getLogger("musicctl")

FOLDER = "covers"
INDEX = "index.json"
LOCK_FILENAME = "covers.lock"
MAX_IMAGE_BYTES = 20 * 1024**2
MAX_CACHE_BYTES = 512 * 1024**2
FULL = 0.9
"""How much of it stays when it is too much, so that the next pictures have room."""
SUFFIXES = (".jpg", ".png", ".webp")
FRONT = 3
"""The picture type "front cover", in ID3 and FLAC."""


@dataclass(frozen=True)
class Known:
    """What the cache knows about one track.

    Attributes:
        image: File name in the cache ("" when the track has no usable picture).
    """

    mtime: int
    size: int
    image: str


def image_suffix(data: bytes) -> str:
    """`.jpg`, `.png` or `.webp` by the first bytes ("" for anything else)."""
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    return ".webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""


def _pictures(path: Path) -> Iterator[tuple[int, bytes]]:
    """
    `(type, data)` of every embedded picture.

    Reading an MP3 this way works even when mutagen cannot identify it.
    """
    if path.suffix.lower() == ".mp3":
        try:
            tags: Any = ID3(path)  # type: ignore[no-untyped-call]
        except ID3NoHeaderError:
            return
    else:
        audio = mutagen.File(path)
        yield from ((p.type, p.data) for p in getattr(audio, "pictures", []))
        tags = getattr(audio, "tags", None)
    if isinstance(tags, ID3):
        yield from ((p.type, p.data) for p in tags.getall("APIC"))  # type: ignore[no-untyped-call]
    elif tags is not None:
        yield from ((FRONT, bytes(data)) for data in tags.get("covr") or [])
        for block in tags.get("metadata_block_picture") or []:
            picture = Picture(base64.b64decode(block))  # type: ignore[no-untyped-call]
            yield picture.type, picture.data


def read_cover(path: Path) -> bytes | None:
    """
    The picture embedded in an audio file as it is, preferably the front cover.

    Anything that is not a JPEG, PNG or WebP of at most `MAX_IMAGE_BYTES` counts as no picture.

    Raises:
        MutagenError, OSError, ValueError: If the file cannot be read.
    """
    usable = [(t, d) for t, d in _pictures(path) if len(d) <= MAX_IMAGE_BYTES and image_suffix(d)]
    return min(usable, key=lambda p: p[0] != FRONT, default=(0, None))[1]


_indexes: dict[Path, tuple[tuple[int, int, int], dict[str, Known]]] = {}
"""The index of each folder as it was last read, with the inode, size and time of its file."""
_room: dict[Path, int] = {}
"""How many bytes of pictures each folder can still take, since this process tidied it."""


def _load_index(folder: Path) -> dict[str, Known]:
    path = folder / INDEX
    try:
        st = path.stat()
        stamp, kept = (st.st_ino, st.st_size, st.st_mtime_ns), _indexes.get(folder)
        if kept is None or kept[0] != stamp:
            rows = json.loads(read_text(path)).items()
            kept = _indexes[folder] = stamp, {name: Known(*row) for name, row in rows}
        return dict(kept[1])
    except FileNotFoundError:
        return {}
    except (ValueError, TypeError, AttributeError) as exc:
        log.warning("Rebuilding unreadable %s: %s", path, exc)
        return {}


def covers(cfg: MusicConfig, names: list[str]) -> list[Path | None]:
    """
    The picture file of each track in `names` (file names in `Tracks/`), None without one.

    A picture that cannot be read is not remembered: it may work the next time.

    Raises:
        UsageError: If a name is a path.
    """
    for name in names:
        if name in ("", ".", "..") or Path(name).name != name or "\0" in name:
            raise UsageError(f"Not the name of a file in Tracks/: {name!r}")
    folder = cfg.state_dir / FOLDER
    index = _load_index(folder)
    found: dict[str, Known] = {}
    images: dict[str, bytes] = {}
    for name in dict.fromkeys(names):
        path = cfg.tracks_dir / name
        if path.suffix.lower() not in AUDIO_EXTENSIONS or not path.is_file():
            continue
        st, known = path.stat(), index.get(name)
        if (
            known is not None
            and (known.mtime, known.size) == (st.st_mtime_ns, st.st_size)
            and (not known.image or (folder / known.image).is_file())
        ):
            continue
        index.pop(name, None)
        try:
            data = read_cover(path)
        except (MutagenError, OSError, ValueError) as exc:
            log.info("Cannot read the cover of %s: %s", name, exc)
            continue
        image = hashlib.sha256(data).hexdigest() + image_suffix(data) if data else ""
        found[name] = Known(st.st_mtime_ns, st.st_size, image)
        if data:
            images[image] = data
    if found:
        _store(cfg, found, images)
        index |= found
    paths = {name: folder / index[name].image for name in names if name in index and index[name].image}
    return [p if (p := paths.get(name)) and p.is_file() else None for name in names]


def _store(cfg: MusicConfig, found: dict[str, Known], images: dict[str, bytes]) -> None:
    """
    Add to the cache, and drop the pictures that these replace.

    All of it is only tidied at the first time in a process and when it is full: that looks at every song.
    """
    folder = cfg.state_dir / FOLDER
    with library_lock(cfg.state_dir, filename=LOCK_FILENAME):
        folder.mkdir(mode=0o700, exist_ok=True)
        for image, data in images.items():
            if not (folder / image).is_file():
                atomic_write_bytes(folder / image, data, 0o600)
        before = _load_index(folder)
        index = before | found
        replaced = {before[name].image for name in found if name in before}
        for image in replaced - {k.image for k in index.values()} - {""}:
            remove(folder / image, missing_ok=True)
        _room[folder] = _room.get(folder, 0) - sum(map(len, images.values()))
        if _room[folder] < 0:
            index = {n: k for n, k in index.items() if (cfg.tracks_dir / n).is_file()}
            _room[folder] = _tidy(folder, {k.image for k in index.values()})
        rows = {n: [k.mtime, k.size, k.image] for n, k in index.items()}
        atomic_write_text(folder / INDEX, json.dumps(rows), 0o600)


def _tidy(folder: Path, used: set[str]) -> int:
    """
    Drop pictures that are not `used`, and the oldest ones when it is too much. Returns how many bytes are free.

    shortcut: drops the oldest, not the least used, and each process counts the room on its own, so `serve` and the
    phone together can go over the limit until one of them tidies again; matters once a library has 512 MiB of covers.
    """
    files = [(p, p.stat()) for p in folder.iterdir() if p.suffix in SUFFIXES]
    too_much = sum(st.st_size for p, st in files if p.name in used) > MAX_CACHE_BYTES
    limit, total = MAX_CACHE_BYTES * (FULL if too_much else 1), 0
    for path, st in sorted(files, key=lambda f: -f[1].st_mtime_ns):
        if path.name in used and total + st.st_size <= limit:
            total += st.st_size
        else:
            remove(path)
    return MAX_CACHE_BYTES - total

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


def _load_index(folder: Path) -> dict[str, Known]:
    path = folder / INDEX
    try:
        return {name: Known(*row) for name, row in json.loads(read_text(path)).items()}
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
    Add to the cache, and drop pictures no track uses and the oldest ones above `MAX_CACHE_BYTES`.

    shortcut: drops the oldest, not the least used; matters once a library has 512 MiB of covers.
    """
    folder = cfg.state_dir / FOLDER
    with library_lock(cfg.state_dir, filename=LOCK_FILENAME):
        folder.mkdir(mode=0o700, exist_ok=True)
        for image, data in images.items():
            if not (folder / image).is_file():
                atomic_write_bytes(folder / image, data, 0o600)
        index = {n: k for n, k in _load_index(folder).items() if (cfg.tracks_dir / n).is_file()} | found
        used = {k.image for k in index.values()}
        files = [(p, p.stat()) for p in folder.iterdir() if p.suffix in SUFFIXES]
        room = MAX_CACHE_BYTES
        for path, st in sorted(files, key=lambda f: -f[1].st_mtime_ns):
            room -= st.st_size
            if path.name not in used or room < 0:
                remove(path)
        rows = {n: [k.mtime, k.size, k.image] for n, k in index.items()}
        atomic_write_text(folder / INDEX, json.dumps(rows), 0o600)

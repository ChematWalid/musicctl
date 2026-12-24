"""
A file on its way to the phone.

It is opened anew for each part and closed again: a song may play for minutes, and Windows lets nobody replace a file
that is open. One that was replaced in between is noticed.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path

from ..errors import UnreadableError
from ..platform.reading import read_part
from .refusal import NOT_FOUND, Refusal

log = logging.getLogger("musicctl")

PART_BYTES = 256 * 1024

type Stamp = tuple[int, int]


class FileChangedError(ConnectionError):
    """Its beginning was sent already, so the connection ends, and the app asks again."""


@dataclass(frozen=True)
class Attachment:
    """
    A file with what it is.

    Attributes:
        stamp: Its size and when it was changed, as it was when it was found.
    """

    path: Path
    kind: str
    stamp: Stamp

    @property
    def size(self) -> int:
        return self.stamp[0]

    @property
    def tag(self) -> str:
        """Another one after each change (`ETag`)."""
        size, changed = self.stamp
        return f'"{changed:x}-{size:x}"'

    def parts(self, start: int, stop: int) -> Iterator[bytes]:
        """All from `start` to `stop`. Raises `FileChangedError` when it is not the same file any more."""
        while start < stop:
            data, stamp = read_part(self.path, start, min(PART_BYTES, stop - start))
            if stamp != self.stamp or not data:
                raise FileChangedError
            start += len(data)
            yield data


def leads_to(path: Path, endings: Collection[str]) -> Path | None:
    """
    The file itself when `path` is a link, as `library add --link` makes them, else `path`.

    None when there is none, or when its own name has none of `endings`: "song.mp3" may lead to a private file.
    """
    try:
        file = path.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return file if file.suffix.lower() in endings else None


def attach(path: Path, endings: Collection[str], kind: str) -> Attachment:
    """What `path` leads to. Raises `Refusal`, also for what is no regular file."""
    file = leads_to(path, endings)
    try:
        if file is not None:
            return Attachment(file, kind, read_part(file, 0, 0)[1])
    except UnreadableError as exc:
        log.info("Not sent: %s", exc)
    raise Refusal(NOT_FOUND, "The library does not have this.")

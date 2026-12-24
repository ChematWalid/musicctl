"""
A file on its way to the phone.

It is opened anew for each part and closed again: a song may play for minutes, and Windows lets nobody replace a file
that is open. One that was replaced in between is noticed.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ..platform.reading import read_part
from .refusal import NOT_FOUND, Refusal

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


def leads_out(folder: Path, path: Path) -> bool:
    """Whether `path`, which stands in `folder`, is a link to somewhere else, or to nothing."""
    try:
        return not path.resolve(strict=True).is_relative_to(folder.resolve(strict=True))
    except (OSError, RuntimeError):
        return True


def attach(folder: Path, name: str, kind: str) -> Attachment:
    """The file `name` in `folder`. Raises `Refusal` when it is gone, or no file of this folder."""
    path = folder / name
    if leads_out(folder, path) or not path.is_file():
        raise Refusal(NOT_FOUND, "The library does not have this.")
    st = path.stat()
    return Attachment(path, kind, (st.st_size, st.st_mtime_ns))

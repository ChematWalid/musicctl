"""Reading files that somebody may be replacing. All of musicctl reads through this or `files.read_bytes`."""

from __future__ import annotations

import errno
import json
import os
import stat
from pathlib import Path
from typing import Any

from ..errors import UnreadableError
from .files import open_itself, read_bytes


def read_text(path: Path, errors: str = "strict") -> str:
    """What is in a text file (UTF-8). Raises `FileNotFoundError`, or `UnreadableError` for any other reason."""
    return read_bytes(path).decode("utf-8", errors).replace("\r\n", "\n").replace("\r", "\n")


def read_if_there(path: Path, errors: str = "strict") -> str | None:
    """The same, but None when there is no such file: to look first whether it is there would be too early."""
    if path.is_dir():
        return None
    try:
        return read_text(path, errors)
    except FileNotFoundError:
        return None


def read_json_if_there(path: Path, missing: Any) -> Any:
    """
    What is in a JSON file, or `missing` when there is no such file.

    Raises:
        ValueError: If it is damaged: no JSON, or not even UTF-8.
        UnreadableError: If it cannot be read. Then `missing` must not take its place.
    """
    text = read_if_there(path)
    return missing if text is None else json.loads(text)


def read_part(path: Path, start: int, size: int) -> tuple[bytes, tuple[int, int]]:
    """
    At most `size` bytes of a file from `start` on, with its whole size and when it was changed.

    It is open only for this moment. Raises `UnreadableError`, also for a link and for what is no regular file.
    """
    try:
        with os.fdopen(open_itself(path), "rb") as file:
            st = os.fstat(file.fileno())
            if not stat.S_ISREG(st.st_mode):
                raise OSError(errno.EINVAL, "It is no regular file")
            file.seek(start)
            return file.read(size), (st.st_size, st.st_mtime_ns)
    except OSError as exc:
        raise UnreadableError(path, exc) from exc

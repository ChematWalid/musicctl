"""Writing a file so that nobody ever reads half of it."""

from __future__ import annotations

import os
import threading
from contextlib import suppress
from pathlib import Path

from .files import remove, replace, set_mode


def atomic_write_text(path: Path, content: str, mode: int | None = None, lasting: bool = False) -> None:
    """`atomic_write_bytes` for text (UTF-8)."""
    atomic_write_bytes(path, content.encode(), mode, lasting)


def atomic_write_bytes(path: Path, data: bytes, mode: int | None = None, lasting: bool = False) -> None:
    """
    Write `data` to `path` via a temp file + rename so readers never see a partial file.

    `mode` sets the permissions; nobody else can read the file before they are set.
    When it fails, nothing of `data` is left behind.

    `lasting` is for what nobody can make again: it is on the drive before it gets its name, as some file systems
    would have the name and nothing in the file after a power cut. It takes time, so caches go without.

    Each writer has a name of its own: `musicctl serve` may write the same cache from two threads.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    remove(tmp, missing_ok=True)
    try:
        with os.fdopen(
            os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else 0o600), "wb"
        ) as f:
            if mode is not None:
                set_mode(f.fileno(), mode)
            f.write(data)
            if lasting:
                f.flush()
                os.fsync(f.fileno())
        replace(tmp, path)
    except BaseException:
        with suppress(OSError):
            remove(tmp, missing_ok=True)
        raise

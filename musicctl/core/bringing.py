"""
The songs that running commands bring into the library and have not put into a playlist yet: no sync deletes them.

Each command has a file with their names, which it holds locked. The lock goes with its process, so what a command
brought that was killed is not kept.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from ..platform.locks import release, take

FOLDER = "bringing"


def _free(folder: Path) -> IO[str]:
    """The first file that nobody holds, locked. None is ever deleted: another command may be about to lock it."""
    folder.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        handle = (folder / f"{number}.lock").open("a+", encoding="utf-8")
        try:
            take(handle)
            return handle
        except BlockingIOError:
            handle.close()
            number += 1


@contextmanager
def names_kept(state_dir: Path) -> Iterator[IO[str]]:
    """The file for the names of one command, until the end of the block. `keep` writes them."""
    with _free(state_dir / FOLDER) as handle:
        handle.truncate(0)
        try:
            yield handle
        finally:
            release(handle)


def keep(handle: IO[str], name: str) -> None:
    """Note a song. Only what is noted before it is copied is safe from the first moment on."""
    handle.write(f"{json.dumps(name)}\n")
    handle.flush()


def being_brought(state_dir: Path) -> set[str]:
    """
    The names of the songs that running commands bring.

    Ask after looking which songs there are: then each of these was noted before.
    """
    found: set[str] = set()
    for path in (state_dir / FOLDER).glob("*.lock"):
        with path.open("a+", encoding="utf-8") as handle:
            try:
                take(handle)
            except BlockingIOError:
                handle.seek(0)
                found.update(json.loads(line) for line in handle if line.endswith("\n"))
            else:
                release(handle)
    return found

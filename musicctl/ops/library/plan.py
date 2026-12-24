"""
What a move is about to do, and what of it is proven: on disk before anything happens, so that it can go on.

`library_move.json` has the folders, `library_move.jsonl` one line for each file whose copy was compared.
Only what has a line there is ever deleted.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from ...core.copying import Stamp
from ...core.fsutil import atomic_write_text
from ...errors import MusicctlError
from ...platform.files import remove
from ...platform.reading import read_if_there, read_text

log = logging.getLogger("musicctl")

PLAN, JOURNAL = "library_move.json", "library_move.jsonl"


@dataclass(frozen=True)
class Plan:
    """The folders of a move.

    Attributes:
        linked: Both places are on one drive: a song only gets another name, nothing is copied.
        link_mode: What `sync.link_mode` has to be there ("": as it is).
    """

    old_tracks: Path
    old_playlists: Path
    tracks: Path
    playlists: Path
    linked: bool
    link_mode: str = ""

    def save(self, state_dir: Path) -> None:
        """Write it down."""
        atomic_write_text(state_dir / PLAN, json.dumps(asdict(self), default=str, ensure_ascii=False))


@dataclass(frozen=True)
class Proof:
    """A file that was compared with its copy.

    Attributes:
        stamp: Of the old file when it was compared.
    """

    new: Path
    stamp: Stamp


def load(state_dir: Path) -> Plan | None:
    """The move that has not ended (None: there is none). Raises `MusicctlError` if it cannot be read."""
    path = state_dir / PLAN
    try:
        data = json.loads(read_text(path))
        return Plan(
            Path(data["old_tracks"]),
            Path(data["old_playlists"]),
            Path(data["tracks"]),
            Path(data["playlists"]),
            bool(data["linked"]),
            str(data["link_mode"]),
        )
    except FileNotFoundError:
        return None
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise MusicctlError(
            f"Cannot read {path}, which tells how far a move of the library is: {exc}"
        ) from exc


def forget(state_dir: Path) -> None:
    """The move is over. The plan goes first: without it, the journal means nothing."""
    remove(state_dir / PLAN, missing_ok=True)
    remove(state_dir / JOURNAL, missing_ok=True)


class Journal:
    """The proofs of a move, by old path."""

    def __init__(self, state_dir: Path) -> None:
        """A line that broke off is left out: that file is compared again."""
        self._path = state_dir / JOURNAL
        self._proofs: dict[Path, Proof] = {}
        text = read_if_there(self._path, "replace") or ""
        for line in filter(None, text.split("\n")):
            try:
                old, new, (size, mtime, inode, device) = json.loads(line)
            except (ValueError, TypeError):
                log.debug("Skipping an unfinished line in %s", self._path)
                continue
            self._proofs[Path(old)] = Proof(Path(new), (size, mtime, inode, device))

    def get(self, old: Path) -> Proof | None:
        """The proof for `old`, whatever has become of it since."""
        return self._proofs.get(old)

    def items(self) -> Iterator[tuple[Path, Proof]]:
        """Every old path with its proof."""
        return iter(list(self._proofs.items()))

    def add(self, old: Path, new: Path, stamp: Stamp) -> None:
        """
        Note that the file at `old`, as `stamp` identifies it, was compared with `new`.

        The newline comes first, so that a line cut short by a crash cannot swallow this one.
        """
        with self._path.open("a", encoding="utf-8") as file:
            file.write("\n" + json.dumps([str(old), str(new), stamp], ensure_ascii=False))
        self._proofs[old] = Proof(new, stamp)

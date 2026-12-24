"""
The files with plays in the state folder: one JSON object per line, added at the end, never deleted.

`plays.jsonl` keeps its first form, since an older musicctl drops lines with other fields. What was added later
about its plays is in a file of its own, `plays-details.jsonl`.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..core.lock import brief_lock
from ..platform.reading import read_text
from .base import Play

log = logging.getLogger("musicctl")

COUNTED = "plays.jsonl"
DETAILS = "plays-details.jsonl"
CLIAMP = "plays-cliamp.jsonl"
IMPORTED = "plays-imported.jsonl"
PHONE = "plays-phone.jsonl"
FILENAMES = (COUNTED, DETAILS, CLIAMP, IMPORTED, PHONE)

LOCK_FILENAME = "plays.lock"

_FIELDS = frozenset(f.name for f in fields(Play))
_TIMES = ("played_at", "logged_at")
_decode = json.JSONDecoder().raw_decode
"""There is less around it than around `json.loads`, for tens of thousands of lines."""


type _Stamp = tuple[int, int, int]


@dataclass(frozen=True)
class _Kept:
    """
    What a file had when it was last read.

    Attributes:
        stamp: Its inode, size and time (None: a line was unreadable, which has to be said each time).
        lines: The play of each line. When the file has grown, only its new lines are parsed.
    """

    stamp: _Stamp | None
    lines: dict[str, Play]
    plays: list[Play]


_kept: dict[Path, _Kept] = {}


def _stamp(path: Path) -> _Stamp | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_ino, st.st_size, st.st_mtime_ns


def _play(line: str) -> Play:
    """A newer musicctl may have written more fields."""
    row, end = _decode(line)
    if end != len(line):
        raise ValueError("something follows the play")
    if not row.keys() <= _FIELDS:
        row = {key: value for key, value in row.items() if key in _FIELDS}
    for key in _TIMES:
        if row.get(key):
            row[key] = datetime.fromisoformat(row[key])
    return Play(**row)


def read(path: Path) -> list[Play]:
    """
    Every play in the file, in the order of recording. Unreadable lines are a warning.

    Not with `splitlines`, which also splits inside of some titles.
    """
    stamp, kept = _stamp(path), _kept.get(path)
    if kept and stamp and kept.stamp == stamp:
        return list(kept.plays)
    try:
        text = read_text(path, "replace")
    except FileNotFoundError:
        return []
    known = kept.lines if kept else {}
    lines: dict[str, Play] = {}
    plays = []
    for line in filter(None, text.split("\n")):
        try:
            lines[line] = play = known.get(line) or _play(line)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            log.warning("Skipping an unreadable line in %s: %s", path, exc)
            stamp = None
            continue
        plays.append(play)
    _kept[path] = _Kept(stamp, lines, plays)
    return list(plays)


def append(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    """
    Write `rows` at the end of the file.

    The newline comes first, so that a line cut short by a crash cannot swallow the next one.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = (json.dumps(row, ensure_ascii=False, default=datetime.isoformat) for row in rows)
    with path.open("a", encoding="utf-8") as f:
        f.write("".join(f"\n{line}" for line in lines))


def row_of(play: Play) -> dict[str, Any]:
    """What a line has to say about `play`: nothing that is empty."""
    return {name: value for name, value in vars(play).items() if value}


def _key(play: Play) -> tuple[datetime, str]:
    return play.played_at, play.path or play.label


def missing(known: Iterable[Play], plays: Iterable[Play]) -> list[Play]:
    """Those of `plays` that are not in `known`; one that is there twice has to be known twice."""
    left = Counter(map(_key, known))
    new = []
    for play in plays:
        if left[_key(play)] > 0:
            left[_key(play)] -= 1
        else:
            new.append(play)
    return new


def add(path: Path, plays: Sequence[Play]) -> int:
    """
    Append those of `plays` that the file does not have, whoever else is doing the same; returns how many.

    Raises:
        OSError: If the file cannot be written, or stays locked.
        UnreadableError: If it is there, but cannot be read.
    """
    with brief_lock(path.with_name(LOCK_FILENAME)):
        new = missing(read(path), plays)
        if new:
            append(path, map(row_of, new))
    return len(new)


def add_new(path: Path, play: Play, is_same: Callable[[Play], bool]) -> bool:
    """
    Append `play`, unless the file has one that `is_same`. Returns whether it was added.

    It is noted as later than every other one, even if the clock was set back. Raises like `add`.
    """
    with brief_lock(path.with_name(LOCK_FILENAME)):
        known = read(path)
        if any(map(is_same, known)):
            return False
        now = datetime.now(UTC)
        noted = max([now, *(p.cursor + timedelta(microseconds=1) for p in known)])
        append(path, [row_of(replace(play, logged_at=noted))])
    return True

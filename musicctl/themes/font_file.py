"""What a font file says about itself: the names of its families, and which letters each can write."""

from __future__ import annotations

import string
import struct
from bisect import bisect_left
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from ..platform.reading import read_part

ENDINGS = (".ttf", ".otf", ".ttc", ".otc")
"""What the GUI can draw with."""
SCRIPTS = {
    "Latin": string.ascii_letters + string.digits,
    "Arabic": "ابتجدرسعقمنهوي",
    "Japanese": "あいのアイン日本",
}
"""Letters that a font has if it can write a script."""
SIGNS = 12
"""The class of fonts that draw signs in the place of letters."""
LARGEST_TABLE = 8 << 20
MOST_FACES = 64
FAMILY, WHOLE_FAMILY = 1, 16
WINDOWS, MACINTOSH, ENGLISH = 3, 1, 0x409

type Tables = dict[bytes, tuple[int, int]]
"""Where each table begins, and its size."""


@dataclass(frozen=True)
class Family:
    """A family of fonts with the scripts that it can write."""

    name: str
    scripts: frozenset[str]


def families(path: Path) -> list[Family]:
    """
    The families in the file that have letters.

    Raises:
        ValueError: If it is damaged, or no font.
        UnreadableError: If it cannot be read.
    """
    file = path.resolve()
    try:
        found = [_family(file, start) for start in _faces(file)]
    except (struct.error, IndexError) as exc:
        raise ValueError(f"{path.name} is damaged") from exc
    return [family for family in found if family]


def _read(file: Path, start: int, size: int) -> bytes:
    if size > LARGEST_TABLE:
        raise ValueError(f"{file.name} says that it has a table of {size} bytes")
    return read_part(file, start, size)[0]


def _faces(file: Path) -> list[int]:
    head = _read(file, 0, 12 + 4 * MOST_FACES)
    if head[:4] != b"ttcf":
        return [0]
    count = min(struct.unpack_from(">I", head, 8)[0], MOST_FACES)
    return list(struct.unpack_from(f">{count}I", head, 12))


def _family(file: Path, start: int) -> Family | None:
    count = struct.unpack(">4xH", _read(file, start, 6))[0]
    rows = struct.iter_unpack(">4s4xII", _read(file, start + 12, 16 * count))
    tables: Tables = {tag: (at, size) for tag, at, size in rows}
    if not {b"name", b"cmap"} <= tables.keys() or _draws_signs(file, tables):
        return None
    name = _name(_read(file, *tables[b"name"]))
    cmap = _read(file, *tables[b"cmap"])
    known = [_letters(cmap[at:]) for at in set(_unicode_parts(cmap))]
    scripts = {
        script
        for script, letters in SCRIPTS.items()
        if all(any(has(ord(letter)) for has in known) for letter in letters)
    }
    return Family(name, frozenset(scripts)) if name and scripts else None


def _draws_signs(file: Path, tables: Tables) -> bool:
    if b"OS/2" not in tables:
        return False
    return _read(file, tables[b"OS/2"][0], 32)[30:31] == bytes([SIGNS])


def _name(table: bytes) -> str:
    """The name of the whole family, in English if it has one."""
    count, texts = struct.unpack_from(">2xHH", table)
    found: dict[tuple[bool, bool], str] = {}
    for system, _, language, which, size, at in struct.iter_unpack(">6H", table[6 : 6 + 12 * count]):
        if which in (FAMILY, WHOLE_FAMILY):
            encoding = "mac_roman" if system == MACINTOSH else "utf-16-be"
            text = table[texts + at : texts + at + size].decode(encoding, "replace").strip()
            is_english = (system, language) in ((WINDOWS, ENGLISH), (MACINTOSH, 0))
            found.setdefault((which == WHOLE_FAMILY, is_english), text)
    return found[max(found)] if found else ""


def _unicode_parts(cmap: bytes) -> Iterator[int]:
    count = struct.unpack_from(">2xH", cmap)[0]
    for system, kind, at in struct.iter_unpack(">HHI", cmap[4 : 4 + 8 * count]):
        if system == 0 or (system == WINDOWS and kind in (1, 10)):
            yield at


def _letters(part: bytes) -> Callable[[int], bool]:
    """What tells whether this part of the table leads from a code to a letter. Fonts of today have one of two forms."""
    form = struct.unpack_from(">H", part)[0]
    if form == 12:
        numbers = struct.unpack_from(f">{3 * struct.unpack_from('>I', part, 12)[0]}I", part, 16)
        firsts, lasts = numbers[::3], numbers[1::3]
        return lambda code: (at := bisect_left(lasts, code)) < len(lasts) and firsts[at] <= code
    if form != 4:
        return lambda code: False
    ends = struct.unpack_from(f">{struct.unpack_from('>H', part, 6)[0] // 2}H", part, 14)
    return partial(_has_short, part, ends)


def _has_short(part: bytes, ends: Sequence[int], code: int) -> bool:
    place, twice = bisect_left(ends, code), 2 * len(ends)
    if place == len(ends):
        return False
    starts, deltas, ranges = (16 + twice * n + 2 * place for n in (1, 2, 3))
    first, delta, offset = (struct.unpack_from(">H", part, at)[0] for at in (starts, deltas, ranges))
    if first > code:
        return False
    if offset == 0:
        return bool((code + delta) & 0xFFFF)
    return bool(struct.unpack_from(">H", part, ranges + offset + 2 * (code - first))[0])

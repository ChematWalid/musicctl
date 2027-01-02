"""LRC parsing and rendering (`[mm:ss.xx] line`, several stamps per line, `[offset:+/-ms]`)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_STAMP = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
_TIMES_IN_FRONT = re.compile(rf"^(?:{_STAMP.pattern}\s*)+")
_HEAD = re.compile(r"^\[[A-Za-z#][^\]:]*:[^\]]*\]$")
"""What is no lyrics, such as `[ar:Juno Reed]`."""
_OFFSET = re.compile(r"^\[offset:\s*([+-]?\d+)\]", re.IGNORECASE | re.MULTILINE)
_WORD_STAMP = re.compile(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>")


@dataclass(frozen=True)
class LyricLine:
    """One timed line.

    Attributes:
        ms: Start time in milliseconds.
        text: Line text ("" for instrumental gaps).
    """

    ms: int
    text: str


def _to_ms(minutes: str, seconds: str) -> int:
    return round((int(minutes) * 60 + float(seconds.replace(":", "."))) * 1000)


def stamp(ms: int) -> str:
    """A time as LRC writes it, without its brackets."""
    minutes, rest = divmod(ms, 60_000)
    return f"{minutes:02d}:{rest / 1000:05.2f}"


def is_synced(text: str) -> bool:
    """Whether `text` contains LRC timestamps."""
    return bool(_STAMP.search(text))


def parse(text: str) -> list[LyricLine]:
    """Timed lines sorted by time (honours `[offset:]`; drops word-level `<mm:ss>` stamps)."""
    offset_match = _OFFSET.search(text)
    offset = int(offset_match.group(1)) if offset_match else 0
    lines: list[LyricLine] = []
    for raw in text.splitlines():
        stamps = list(_STAMP.finditer(raw))
        if not stamps:
            continue
        body = _WORD_STAMP.sub("", raw[stamps[-1].end() :]).strip()
        lines += [LyricLine(max(0, _to_ms(m.group(1), m.group(2)) - offset), body) for m in stamps]
    return sorted(lines, key=lambda line: line.ms)


def unreadable(text: str) -> tuple[int, str] | None:
    """
    The number of the first line from which `parse` would lose words, and the line; None when there is none.

    Words are lost without a time in front of them, and before a second time.
    """
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.removeprefix("\ufeff").strip()
        words = _TIMES_IN_FRONT.sub("", line, count=1)
        if words and not _HEAD.match(line) and (words == line or _STAMP.search(words)):
            return number, line
    return None


def render(lines: list[LyricLine]) -> str:
    """LRC text for `lines`."""
    return "\n".join(f"[{stamp(line.ms)}]{line.text}" for line in lines) + "\n"


def current_index(lines: list[LyricLine], ms: int) -> int:
    """Index of the line being sung at `ms` (-1 before the first line)."""
    lo, hi = 0, len(lines)
    while lo < hi:
        mid = (lo + hi) // 2
        if lines[mid].ms <= ms:
            lo = mid + 1
        else:
            hi = mid
    return lo - 1

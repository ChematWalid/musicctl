"""LRC parsing and rendering (`[mm:ss.xx] line`, several stamps per line, `[offset:+/-ms]`)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_STAMP = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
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


def render(lines: list[LyricLine]) -> str:
    """LRC text for `lines`."""
    out = []
    for line in lines:
        minutes, rest = divmod(line.ms, 60_000)
        out.append(f"[{minutes:02d}:{rest / 1000:05.2f}]{line.text}")
    return "\n".join(out) + "\n"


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

"""The lyrics of a song as data, and the same data from somebody who edited it."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import UsageError
from .files import read, read_words
from .lrc import LyricLine, is_synced, parse, render
from .words import Word, WordLine, parse_enhanced

STEP_MS = 10
"""LRC has hundredths of a second."""
WRONG = 'The lyrics are a list of lines such as {"start": 12.5, "text": "..."}, with the seconds, or null without times.'


@dataclass(frozen=True)
class Line:
    """A line that somebody wrote; `ms` is None in lyrics without times."""

    ms: int | None
    text: str
    words: tuple[Word, ...] = ()


def timed(path: Path) -> list[dict[str, Any]]:
    """
    The lyric lines with their times in seconds.

    Only measured times are told: a guess for each word would look like a fact.
    """
    return [
        {
            "start": line.ms / 1000,
            "end": line.end / 1000,
            "text": line.text,
            "words": [] if line.estimated else [{"start": w.ms / 1000, "text": w.text} for w in line.words],
        }
        for line in read_words(path)
    ]


def lines_of(path: Path) -> list[dict[str, Any]]:
    """The same, and the lines of lyrics without times, whose `start` and `end` are None."""
    plain = read(path).plain.strip().splitlines()
    return timed(path) or [{"start": None, "end": None, "text": text, "words": []} for text in plain]


def from_json(text: str) -> list[Line]:
    """Lines as `lines_of` tells them; `end` and everything else is left out. Raises `UsageError`."""
    try:
        return [_line(row) for row in json.loads(text)]
    except (ValueError, TypeError, LookupError, AttributeError, OverflowError) as exc:
        raise UsageError(f"{WRONG} ({exc})") from exc


def _line(row: dict[str, Any]) -> Line:
    words = tuple(Word(_ms(word["start"]), _text(word["text"])) for word in row.get("words") or ())
    return Line(None if row["start"] is None else _ms(row["start"]), _text(row["text"]), words)


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"no text: {value!r}")
    return value


def _ms(seconds: object) -> int:
    if isinstance(seconds, bool) or not isinstance(seconds, int | float):
        raise TypeError(f"no number of seconds: {seconds!r}")
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"no time in a song: {seconds}")
    return round(seconds * 1000 / STEP_MS) * STEP_MS


def from_lrc(text: str) -> list[Line]:
    """Lines of a `.lrc`, with the times of the words if it has any, or of a text without times."""
    if not is_synced(text):
        return [Line(None, line) for line in text.strip().splitlines()]
    words = {line.ms: line.words for line in parse_enhanced(text)}
    return [Line(line.ms, line.text, words.get(line.ms, ())) for line in parse(text)]


def checked(lines: Iterable[Line], before: list[WordLine]) -> list[Line]:
    """
    `lines` in their order, as they can be saved. Raises `UsageError`.

    A line that was moved takes its words along, as they are in `before`; words that are not those of the text go.
    """
    places = {line.words: line.ms for line in before}
    found = [_checked(line, places) for line in lines]
    if not any(line.text for line in found):
        raise UsageError("There is no text. `lyrics remove` removes the lyrics of a song.")
    if len({line.ms is None for line in found}) > 1:
        raise UsageError("Either every line has a time, or none.")
    found.sort(key=lambda line: line.ms or 0)
    plain = [LyricLine(line.ms or 0, line.text) for line in found]
    if any(is_synced(line.text) for line in plain) or (
        found[0].ms is not None and parse(render(plain)) != plain
    ):
        raise UsageError("A line has a time that no song has, or one in its text.")
    return found


def _checked(line: Line, places: dict[tuple[Word, ...], int]) -> Line:
    text = " ".join(line.text.split())
    if line.ms is None or "".join(word.text for word in line.words).split() != text.split():
        return Line(line.ms, text)
    moved = line.ms - places.get(line.words, line.ms)
    return Line(line.ms, text, tuple(Word(max(0, word.ms + moved), word.text) for word in line.words))

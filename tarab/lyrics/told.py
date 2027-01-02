"""The lyrics of a song as data, and the same data from somebody who edited it."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ..errors import LineError, UsageError
from .files import read, read_words
from .lrc import LyricLine, is_synced, parse, render, stamp, unreadable
from .words import Word, WordLine, parse_enhanced
from .words_kept import corrected, kept_words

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


def as_text(lines: Iterable[dict[str, Any]], with_words: bool = False) -> str:
    """
    `lines_of` for somebody who edits them: one line each, with its time in front if it has one.

    `with_words` puts the times of the words in front of them too, for lines that have such.
    """
    return "\n".join(_as_text(line, with_words) for line in lines)


def _as_text(line: dict[str, Any], with_words: bool) -> str:
    if line["start"] is None:
        return str(line["text"])
    text = line["text"]
    if with_words and line["words"]:
        text = "".join(f"<{stamp(_ms(word['start']))}>{word['text']}" for word in line["words"])
    return f"[{stamp(_ms(line['start']))}] {text}".rstrip()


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
    return _step(seconds * 1000)


def _step(ms: float) -> int:
    return round(ms / STEP_MS) * STEP_MS


def from_lrc(text: str) -> list[Line]:
    """
    Lines of a `.lrc`, with the times of the words if it has any, or of a text without times.

    Raises `LineError` about a line that would not come along. Heads such as `[ar:…]` are no lyrics.
    """
    if not is_synced(text):
        return [Line(None, line) for line in text.strip().splitlines()]
    if lost := unreadable(text):
        number, line = lost
        if is_synced(line):
            raise LineError(number, "has a time behind other words. Times go in front of the line.")
        raise LineError(
            number,
            "has no time, but others have one. Put one in front, such as [00:21.00], or take all times away.",
        )
    words = {line.ms: line.words for line in parse_enhanced(text)}
    return [Line(_step(line.ms), line.text, words.get(line.ms, ())) for line in parse(text)]


def from_edited(text: str, before: list[WordLine]) -> list[Line]:
    """
    The lines of `as_text` after somebody edited it, in the same way.

    When the text shows no times of words, a line of `before` keeps them, also one that was corrected, and takes them
    along when it was moved. Of several with one text, such as a chorus, it is the nearest. Raises `LineError` about
    times of words that run backwards.
    """
    measured = [line for line in before if not line.estimated]
    _refuse_backwards(text, {line.words for line in measured})
    lines = from_lrc(text)
    return lines if any(line.words for line in lines) else [_known(line, measured) for line in lines]


def _known(line: Line, measured: list[WordLine]) -> Line:
    if line.ms is None or not line.text:
        return line
    ms = line.ms
    same = [it for it in measured if it.text.split() == line.text.split()]
    if same:
        return replace(line, words=min(same, key=lambda it: abs(it.ms - ms)).words)
    origin = corrected(line.text, ms, measured)
    return replace(line, words=kept_words(origin, ms, line.text)) if origin else line


def _refuse_backwards(text: str, known: set[tuple[Word, ...]]) -> None:
    """Those of `known` came that way, and do not keep anybody from changing another line."""
    for number, raw in enumerate(text.splitlines(), 1):
        for line in parse_enhanced(raw):
            starts = [word.ms for word in line.words]
            if starts != sorted(starts) and line.words not in known:
                raise LineError(number, "has words that begin before the one in front of them.")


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

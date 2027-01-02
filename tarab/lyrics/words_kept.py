"""The times of the words of a line whose text was corrected."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from itertools import pairwise

from .words import Word, WordLine

_WORDS = re.compile(r"\S+\s*")
_LETTERS = re.compile(r".", re.DOTALL)
ALIKE = 0.6
"""From here on a line counts as a corrected one: a few other letters, or one other word of several."""


def corrected(text: str, ms: int, before: list[WordLine]) -> WordLine | None:
    """The line of `before` that `text` at `ms` is a correction of: the nearest in time of those that it is like."""
    like = [
        line
        for line in before
        if line.ms == ms or SequenceMatcher(None, line.text, text, autojunk=False).ratio() >= ALIKE
    ]
    return min(like, key=lambda line: abs(line.ms - ms), default=None)


def kept_words(line: WordLine, ms: int, text: str) -> tuple[Word, ...]:
    """
    The words of `text`, the corrected `line`, which begins at `ms` now.

    Those that stay keep their times, and one in the place of another has that one's. A new one goes with the one
    before it, and lights up with it. There are none when nothing of `line` is left. Where words are not apart, as in
    Chinese or in syllables, the same is done with letters.
    """
    apart = all(word.text[-1:].isspace() for word in line.words[:-1])
    unit = _WORDS if apart else _LETTERS
    starts: dict[int, int] = {}
    old: list[str] = []
    for word in line.words:
        starts[len(old)] = word.ms
        old += unit.findall(word.text)
    new = unit.findall(text)
    places = _places(starts, [it.strip() for it in old], [it.strip() for it in new])
    begins = sorted(places)
    return tuple(
        Word(max(0, places[begin] + ms - line.ms), "".join(new[0 if begin == begins[0] else begin : end]))
        for begin, end in pairwise([*begins, len(new)])
    )


def _places(starts: dict[int, int], old: list[str], new: list[str]) -> dict[int, int]:
    """Where in `new` each time of `starts`, which are places in `old`, belongs."""
    match = SequenceMatcher(None, old, new, autojunk=False)
    if not match.ratio():
        return {}
    return {
        new_from + step: starts[old_from + step]
        for _, old_from, old_to, new_from, new_to in match.get_opcodes()
        for step in range(min(old_to - old_from, new_to - new_from))
        if old_from + step in starts
    }

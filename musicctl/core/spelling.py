"""What somebody may have meant by a word that does not exist."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from difflib import SequenceMatcher, get_close_matches
from itertools import islice, product

from .naming import fold

CUTOFF = 0.75
"""How alike two words must be: 1 is the same."""
LENGTHS = 2
"""How many letters may be missing or too many."""
NEAREST = 3
"""Tried for each word."""
TRIES = 9
"""Of all words together."""
SHORTEST = 3
"""Letters: a shorter word is like too many others."""
_WORD = re.compile(r"\w+")


def nearest(word: str, known: Mapping[str, int]) -> list[str]:
    """
    The words of `known` that are most like the folded `word`, the best first.

    `known` has how often each one is there: of two that are equally like it, the common one wins. The first
    two letters are rarely both wrong, and looking at fewer words is what makes this fast.

    Nor for a number: 1998 is no mistyped 1999.
    """
    if len(word) < SHORTEST or any(ch.isdigit() for ch in word):
        return []
    first, second = word[:1], word[1:2]
    alike = [
        other
        for other in known
        if abs(len(other) - len(word)) <= LENGTHS and (other[:1] == first or other[1:2] == second)
    ]
    found = get_close_matches(word, alike, NEAREST * 3, CUTOFF)
    found.sort(key=lambda other: (-SequenceMatcher(None, other, word).ratio(), -known[other]))
    return found[:NEAREST]


def corrections(query: str, known: Mapping[str, int]) -> Iterator[str]:
    """
    `query` with every unknown word replaced by one like it, the likeliest first; nothing if there is none.

    The last word may be the beginning of a known one, as while it is typed.
    """
    words = [fold(word) for word in _WORD.findall(query)]
    choices: dict[str, list[str]] = {}
    for i, word in enumerate(words):
        begins = i == len(words) - 1 and any(other.startswith(word) for other in known)
        if word not in known and not begins:
            choices[word] = nearest(word, known)
    if not choices:
        return
    for chosen in islice(product(*choices.values()), TRIES):
        yield _replaced(query, dict(zip(choices, chosen, strict=True)))


def _replaced(query: str, meant: Mapping[str, str]) -> str:
    return _WORD.sub(lambda found: meant.get(fold(found[0]), found[0]), query)

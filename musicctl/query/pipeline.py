"""
Pipeline syntax: text -> `Pipeline(Call, ...)`.

    pipeline := call ("|" call)*
    call     := NAME argument* | NAME argument* "(" pipeline ")"

`add into Liked (recommend --genre rap)` means `recommend --genre rap | add Liked`. A stage
registered as `raw` (`where`) receives the rest of its call unparsed, parentheses included.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from itertools import pairwise

from ..errors import UsageError


@dataclass(frozen=True)
class Call:
    """One stage: its name, its arguments, and a nested pipeline providing its input (or None)."""

    name: str
    args: tuple[str, ...]
    input: Pipeline | None = None


@dataclass(frozen=True)
class Pipeline:
    """Stages applied from left to right."""

    calls: tuple[Call, ...]


def _scan(text: str) -> list[tuple[int, str, int]]:
    """`(position, character, depth)` of every `|`, `(`, `)` and apostrophe (Don't) outside quotes."""
    marks = []
    quote, depth, escaped = "", 0, False
    for i, ch in enumerate(text):
        if escaped:
            escaped = False
        elif ch == "\\" and quote != "'":
            escaped = True
        elif quote:
            quote = "" if ch == quote else quote
        elif ch == '"' or (ch == "'" and (i == 0 or not text[i - 1].isalnum())):
            quote = ch
        elif ch == "'":
            marks.append((i, ch, depth))
        elif ch in "|()":
            depth -= ch == ")"
            if depth < 0:
                raise UsageError("Pipeline: unexpected ')'")
            marks.append((i, ch, depth))
            depth += ch == "("
    if quote or depth:
        raise UsageError(f"Pipeline: missing {quote or ')'}")
    return marks


def _parse_call(text: str, raw_stages: set[str]) -> Call:
    text = text.strip()
    name, _, rest = text.partition(" ")
    if not name:
        raise UsageError("Pipeline: empty stage")
    if name in raw_stages:
        return Call(name, (rest.strip(),))
    nested = None
    marks = _scan(rest)
    opening = next((i for i, ch, depth in marks if ch == "(" and depth == 0), None)
    if opening is not None:
        if not rest.rstrip().endswith(")"):
            raise UsageError(f"Pipeline: nothing may follow the (...) of '{name}'")
        nested = parse_pipeline(rest.rstrip()[opening + 1 : -1], raw_stages)
        rest = rest[:opening]
    for i in (i for i, ch, _depth in reversed(marks) if ch == "'" and i < len(rest)):
        rest = f"{rest[:i]}\\{rest[i:]}"
    try:
        args = shlex.split(rest)
    except ValueError as exc:
        raise UsageError(f"Pipeline: {exc} in '{text}'") from exc
    return Call(name, tuple(args), nested)


def parse_pipeline(text: str, raw_stages: set[str]) -> Pipeline:
    """
    Syntax tree of `text`.

    Raises:
        UsageError: On unbalanced quotes or parentheses, and empty stages.
    """
    cuts = [-1, *(i for i, ch, depth in _scan(text) if ch == "|" and depth == 0), len(text)]
    return Pipeline(tuple(_parse_call(text[a + 1 : b], raw_stages) for a, b in pairwise(cuts)))

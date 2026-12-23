"""
Syntax tree of the musicctl language. Plain data: no argparse, no registries, no library.

Positions are offsets into `Source.text`. They are ignored when trees are compared, so two texts
with the same meaning give equal trees.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..errors import UsageError
from ..ui.progress import display_width

SHOWN = 60
"""Characters shown on each side of a mistake in a long line."""


def _printable(text: str) -> str:
    """`text` on one line, without anything a terminal would act on."""
    return "".join(ch if ch.isprintable() else " " for ch in text)


@dataclass(frozen=True)
class Source:
    """A program text.

    Attributes:
        words: Start -> end of every argument that the shell had already split (`of_words`). Such an
            argument is one word, whatever it contains.
    """

    text: str
    words: dict[int, int] = field(default_factory=dict)

    @classmethod
    def of_words(cls, args: list[str]) -> Source:
        """The program that was typed as separate shell arguments."""
        text, words = "", {}
        for arg in args:
            if arg:
                words[len(text)] = len(text) + len(arg)
            text += (arg or '""') + " "
        return cls(text[:-1], words)

    def error(
        self, message: str, start: int, end: int | None = None, kind: type[UsageError] = UsageError
    ) -> UsageError:
        """
        An error that shows the line with a caret under `start:end` (nothing to show: only the message).

        The message may quote the text, so what cannot be printed is replaced in both.
        """
        message = _printable(message)
        if not self.text.strip():
            return kind(message)
        line_start = self.text.rfind("\n", 0, start) + 1
        line_end = len(self.text[:start]) + len(self.text[start:].partition("\n")[0])
        first = max(line_start, start - SHOWN)
        last = min(line_end, max(start, end or 0) + SHOWN, start + 2 * SHOWN)
        cut = "…" if first > line_start else ""
        rest = "…" if last < line_end else ""
        indent = " " * display_width(cut + _printable(self.text[first:start]))
        carets = "^" * max(1, display_width(_printable(self.text[start : min(end or start, last)])))
        return kind(f"{message}\n  {cut}{_printable(self.text[first:last])}{rest}\n  {indent}{carets}")


@dataclass(frozen=True)
class Word:
    """A name or value, without its quotes."""

    text: str
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)
    quoted: bool = field(default=False, compare=False)


@dataclass(frozen=True)
class Text:
    """Filter: a bare word, searched in the track's names."""

    word: Word


@dataclass(frozen=True)
class Term:
    """Filter: `field op value`."""

    field: Word
    op: str
    value: Word


@dataclass(frozen=True)
class And:
    """Filter: all parts match."""

    parts: tuple[Filter, ...]


@dataclass(frozen=True)
class Or:
    """Filter: any part matches."""

    parts: tuple[Filter, ...]


@dataclass(frozen=True)
class Not:
    """Filter: the part does not match."""

    part: Filter


type Filter = Text | Term | And | Or | Not


@dataclass(frozen=True)
class Call:
    """One stage or command.

    Attributes:
        filter: The filter of a stage that takes one (None: empty).
        text: What follows the name, for stages that take a filter or their text unparsed.
        input: The pipeline in `(...)` that provides its tracks.
    """

    name: Word
    args: tuple[Word, ...] = ()
    filter: Filter | None = None
    text: str = ""
    input: Pipeline | None = None


@dataclass(frozen=True)
class Pipeline:
    """One statement: calls from left to right, a clause (`limit 5`) being an ordinary call."""

    calls: tuple[Call, ...]
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)

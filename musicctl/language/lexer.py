"""
Text -> tokens with positions.

The parser asks for the next token, because the same characters mean different things in the two
places of the language:

- `word`: names and arguments, with the quoting rules of a POSIX shell (`"My Mix"`, `'b(c'`,
  `\\|`), except that an apostrophe inside a word is ordinary text (Don't), and on Windows a
  backslash before anything that needs none (C:\\Music).
- `condition`: filters, where a quoted text ends at the next such quote and a backslash stays, so
  that regular expressions need no escaping.

`|`, `(`, `)` and a `;` at the end of a word separate in both; `Steins;Gate` is one word. In a
filter outside a pipeline (`list --where`) or in parentheses `|` and `;` are ordinary characters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..platform.programs import escapes
from .syntax import Source, Term, Word

BLANKS = " \t\r\n"


def _condition(bare: str) -> re.Pattern[str]:
    value = rf""""[^"]*"|'[^']*'|{bare}"""
    return re.compile(
        rf"(?P<field>[A-Za-z_][\w-]*)\s*(?P<op><=|>=|!=|[:=<>~])\s*(?P<value>{value})|(?P<word>{value})"
    )


_ALONE = _condition(r"[^\s()]+")
_IN_PIPELINE = _condition(rf"(?:\\[^\s()]|[^\s()|;]|;(?![{BLANKS}]|\Z))+")


@dataclass(frozen=True)
class Token:
    """A separator (`kind` is its character), the `end`, or a `word` or `term` with its `value`."""

    kind: str
    start: int
    end: int
    value: Word | Term | None = None


def unquote(text: str) -> str:
    """`text` without one pair of surrounding quotes."""
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'" else text


class Lexer:
    """Reads tokens of `source` at any position."""

    def __init__(self, source: Source, pipeline: bool = True) -> None:
        self.source = source
        self.text = source.text
        self.pipeline = pipeline
        separators = {s: e for s, e in source.words.items() if self.text[s:e] in ("|", ";", "(", ")")}
        self._separators = sorted(separators)

    def _separator(self, pos: int) -> Token | None:
        ch = self.text[pos : pos + 1]
        if not ch:
            return Token("end", pos, pos)
        if self.source.words:
            if self.source.words.get(pos) != pos + 1:
                return None
        elif ch == ";" and self.text[pos + 1 : pos + 2] not in ("", *BLANKS):
            return None
        return Token(ch, pos, pos + 1) if ch in "|;()" else None

    def skip(self, pos: int) -> int:
        """The next position that holds no white space."""
        while self.text[pos : pos + 1].isspace():
            pos += 1
        return pos

    def _blank(self, pos: int) -> bool:
        """Whether a word ends here. A no-break space belongs to it, unless nothing but space follows."""
        ch = self.text[pos : pos + 1]
        return ch.isspace() and (ch in BLANKS or self._separator(self.skip(pos)) is not None)

    def word(self, pos: int) -> Token:
        """The next name or argument. Raises `UsageError` when a quote is not closed."""
        text, words = self.text, self.source.words
        while pos not in words and self._blank(pos):
            pos += 1
        if found := self._separator(pos):
            return found
        if pos in words:
            return Token("word", pos, words[pos], Word(text[pos : words[pos]], pos, words[pos]))
        return self._shell_word(pos)

    def _shell_word(self, start: int) -> Token:
        text, pos, out = self.text, start, ""
        quote, opened, quoted = "", start, False
        while pos < len(text):
            ch = text[pos]
            after = text[pos + 1 : pos + 2]
            if ch == "\\" and (not quote or (quote == '"' and after in ('"', "\\"))) and escapes(after):
                pos, quoted = pos + 1, True
                if pos == len(text):
                    raise self.source.error("Nothing follows the '\\'", pos - 1)
                out += text[pos]
            elif quote:
                if ch == quote:
                    quote = ""
                else:
                    out += ch
            elif ch == '"' or (ch == "'" and (pos == start or not text[pos - 1].isalnum())):
                quote, opened, quoted = ch, pos, True
            elif self._blank(pos) or (ch in "|;()" and self._separator(pos)):
                break
            else:
                out += ch
            pos += 1
        if quote:
            raise self.source.error(f"Missing closing {quote}", opened, len(text))
        return Token("word", start, pos, Word(out, start, pos, quoted))

    def condition(self, pos: int, grouped: bool = False) -> Token:
        """
        The next `field op value`, word or separator of a filter. Raises `UsageError` like `word`.

        `bare` takes every character that is not handled before it.

        Args:
            grouped: Inside parentheses, where `|` and `;` are ordinary characters.
        """
        pipeline = self.pipeline and not grouped
        pos = self.skip(pos)
        found = self._separator(pos)
        if found and (pipeline or found.kind not in ("|", ";")):
            return found
        if self.text[pos] in "()":
            return Token(self.text[pos], pos, pos + 1)
        inline = pipeline and not self.source.words
        limit = next((s for s in self._separators if s > pos and pipeline), len(self.text))
        match = (_IN_PIPELINE if inline else _ALONE).match(self.text, pos, limit)
        assert match is not None
        if match["field"]:
            name = Word(match["field"], *match.span("field"))
            return Token("term", pos, match.end(), Term(name, match["op"], self._value(match, "value")))
        return Token("word", pos, match.end(), self._value(match, "word"))

    def _value(self, match: re.Match[str], group: str) -> Word:
        raw, (start, end) = match[group], match.span(group)
        text = unquote(raw)
        if raw[0] in "\"'" and text == raw:
            raise self.source.error(f"Missing closing {raw[0]} in {raw}", start, end)
        return Word(text, start, end, text != raw)

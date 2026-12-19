"""
Boolean track filters, e.g. `genre:rap AND (plays>3 OR added<30) NOT artist:"Chase Atlantic"`.

Grammar (keywords in any case, AND may be left out):

    or    := and ("OR" and)*
    and   := not ("AND"? not)*
    not   := "NOT" not | "(" or ")" | term
    term  := FIELD OP VALUE | WORD

`:` contains (equals for numbers), `=` / `!=` whole value, `~` regular expression,
`<` `<=` `>` `>=` numbers. A bare word matches the artist, title, album or filename.
New fields register with `FIELDS.register(...)`.
"""

from __future__ import annotations

import operator
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Literal, Protocol

from ..core.naming import fold
from ..errors import UsageError
from ..registry import Registry

if TYPE_CHECKING:
    from ..smart.engine import Candidate, EvalContext

type Value = str | float | bool


@dataclass(frozen=True)
class Field:
    """A filterable track property.

    Attributes:
        kind: Decides which operators and values are accepted.
        get: Reads the property of one track.
        help: One line for the reference.
    """

    kind: Literal["text", "number", "flag"]
    get: Callable[[Candidate, EvalContext], Value]
    help: str


FIELDS: Registry[Field] = Registry("filter field", "musicctl.filter_fields")


class Node(Protocol):
    """A filter that decides whether one track matches."""

    def match(self, c: Candidate, ctx: EvalContext) -> bool:
        """Whether `c` passes."""
        ...


@dataclass(frozen=True)
class Everything:
    """The empty filter."""

    def match(self, c: Candidate, ctx: EvalContext) -> bool:
        """Always true."""
        return True


@dataclass(frozen=True)
class And:
    """All parts match."""

    parts: tuple[Node, ...]

    def match(self, c: Candidate, ctx: EvalContext) -> bool:
        """Stops at the first part that fails."""
        return all(p.match(c, ctx) for p in self.parts)


@dataclass(frozen=True)
class Or:
    """Any part matches."""

    parts: tuple[Node, ...]

    def match(self, c: Candidate, ctx: EvalContext) -> bool:
        """Stops at the first part that matches."""
        return any(p.match(c, ctx) for p in self.parts)


@dataclass(frozen=True)
class Not:
    """The part does not match."""

    part: Node

    def match(self, c: Candidate, ctx: EvalContext) -> bool:
        """Negation."""
        return not self.part.match(c, ctx)


@dataclass(frozen=True)
class Word:
    """A bare word: anywhere in the track's names."""

    text: str

    def match(self, c: Candidate, ctx: EvalContext) -> bool:
        """Substring of label, filename or album."""
        return fold(self.text) in fold(f"{c.label} {c.filename} {ctx.tags_of(c).album}")


_COMPARE: dict[str, Callable[[float, float], bool]] = {
    ":": operator.eq,
    "=": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}
_TEXT_OPS = (":", "=", "!=", "~")
_FLAGS = {"yes": True, "true": True, "1": True, "no": False, "false": False, "0": False}


@dataclass(frozen=True)
class Term:
    """`field op value`, validated by `make_term`."""

    field: str
    op: str
    value: Value

    def match(self, c: Candidate, ctx: EvalContext) -> bool:
        """Compare the track's property with the value."""
        actual = FIELDS.get(self.field).get(c, ctx)
        if not isinstance(self.value, str):
            return _COMPARE[self.op](float(actual), float(self.value))
        if self.op == "~":
            return re.search(self.value, str(actual), re.IGNORECASE) is not None
        have, want = fold(str(actual)), fold(self.value)
        if self.op == ":":
            return want in have
        return (have == want) == (self.op == "=")


def make_term(name: str, op: str, raw: str) -> Term:
    """
    Build a validated term.

    Raises:
        UsageError: Unknown field, or an operator/value the field does not support.
    """
    name = name.lower().replace("-", "_")
    kind = FIELDS.get(name).kind
    if kind == "text":
        if op not in _TEXT_OPS:
            raise UsageError(f"'{name}' is text: use one of {' '.join(_TEXT_OPS)}")
        if op == "~":
            try:
                re.compile(raw)
            except re.error as exc:
                raise UsageError(f"Invalid pattern for '{name}': {exc}") from exc
        return Term(name, op, raw)
    if op == "~":
        raise UsageError(f"'{name}' is not text: use : or =")
    if kind == "flag":
        if raw.lower() not in _FLAGS or op not in (":", "=", "!="):
            raise UsageError(f"'{name}' takes yes or no")
        return Term(name, op, _FLAGS[raw.lower()])
    minutes, colon, seconds = raw.partition(":")
    try:
        return Term(name, op, int(minutes) * 60 + int(seconds) if colon else float(raw))
    except ValueError as exc:
        raise UsageError(f"'{name}' needs a number, got {raw!r}") from exc


_TOKEN = re.compile(
    r"""\s*(?:
        (?P<paren>[()])
      | (?P<field>[A-Za-z_][\w-]*)\s*(?P<op><=|>=|!=|[:=<>~])\s*(?P<value>"[^"]*"|'[^']*'|[^\s()]+)
      | (?P<word>"[^"]*"|'[^']*'|[^\s()]+)
    )""",
    re.VERBOSE,
)


def unquote(text: str) -> str:
    """`text` without one pair of surrounding quotes."""
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'" else text


class _Parser:
    def __init__(self, text: str) -> None:
        self.tokens = list(_TOKEN.finditer(text.strip()))
        for value in (t["value"] or t["word"] or "" for t in self.tokens):
            if value[:1] in ('"', "'") and unquote(value) == value:
                raise UsageError(f"Filter: missing closing {value[0]} in {value}")
        self.pos = 0

    def peek(self) -> str:
        """Upper-cased keyword or parenthesis at the cursor ("" for terms, "END" at the end)."""
        if self.pos >= len(self.tokens):
            return "END"
        token = self.tokens[self.pos]
        word = token["paren"] or (token["word"] or "").upper()
        return word if word in ("(", ")", "AND", "OR", "NOT") else ""

    def either(self) -> Node:
        parts = [self.both()]
        while self.peek() == "OR":
            self.pos += 1
            parts.append(self.both())
        return parts[0] if len(parts) == 1 else Or(tuple(parts))

    def both(self) -> Node:
        parts = [self.negated()]
        while self.peek() in ("AND", "NOT", "(", ""):
            if self.peek() == "AND":
                self.pos += 1
            parts.append(self.negated())
        return parts[0] if len(parts) == 1 else And(tuple(parts))

    def negated(self) -> Node:
        kind = self.peek()
        if kind in ("END", ")", "AND", "OR"):
            found = "the end" if kind == "END" else f"'{kind}'"
            raise UsageError(f"Filter: expected a condition but found {found}")
        token = self.tokens[self.pos]
        self.pos += 1
        if kind == "NOT":
            return Not(self.negated())
        if kind == "(":
            inner = self.either()
            if self.peek() != ")":
                raise UsageError("Filter: missing ')'")
            self.pos += 1
            return inner
        if token["field"]:
            return make_term(token["field"], token["op"], unquote(token["value"]))
        if token["word"][-1] in ":=<>~":
            raise UsageError(f"Filter: '{token['word']}' needs a value (quote it to search for the text)")
        return Word(unquote(token["word"]))


def parse(text: str) -> Node:
    """
    Filter tree for `text` (empty text matches everything).

    Raises:
        UsageError: On syntax errors, unknown fields and invalid values.
    """
    if not text.strip():
        return Everything()
    parser = _Parser(text)
    node = parser.either()
    if parser.peek() != "END":
        raise UsageError("Filter: unexpected ')'")
    return node


@cache
def _script_of(char: str) -> str:
    return unicodedata.name(char, "UNKNOWN").split()[0].lower()


def scripts(text: str) -> str:
    """Writing systems used by the letters of `text`, e.g. `arabic` or `arabic latin`."""
    return " ".join(sorted({_script_of(ch) for ch in text if ch.isalpha()}))


def _days_since(timestamp: float, ctx: EvalContext) -> float:
    return (ctx.now.timestamp() - timestamp) / 86400


def _last_played(c: Candidate, ctx: EvalContext) -> float:
    played = ctx.plays_of(c)
    return _days_since(played.last_played.timestamp(), ctx) if played else float("inf")


for _name, _field in {
    "artist": Field("text", lambda c, ctx: ctx.tags_of(c).artist or c.artist, "artist"),
    "title": Field("text", lambda c, ctx: ctx.tags_of(c).title or c.title, "title"),
    "album": Field("text", lambda c, ctx: ctx.tags_of(c).album, "album"),
    "genre": Field("text", lambda c, ctx: ctx.tags_of(c).genre, "genre"),
    "file": Field("text", lambda c, ctx: c.filename, "filename in Tracks/"),
    "lyrics": Field("text", lambda c, ctx: ctx.lyrics.get(c.filename, ""), "lyrics text"),
    "playlist": Field("text", lambda c, ctx: ctx.playlists_of(c), "name of a playlist containing it"),
    "script": Field(
        "text", lambda c, ctx: scripts(c.label), "writing system of artist and title: arabic, latin..."
    ),
    "year": Field("number", lambda c, ctx: ctx.tags_of(c).year, "release year (0 when unknown)"),
    "duration": Field(
        "number", lambda c, ctx: ctx.tags_of(c).duration or c.duration, "length in seconds or m:ss"
    ),
    "bitrate": Field("number", lambda c, ctx: ctx.tags_of(c).bitrate, "average kbit/s (0 when unknown)"),
    "plays": Field("number", lambda c, ctx: p.count if (p := ctx.plays_of(c)) else 0, "play count"),
    "last_played": Field("number", _last_played, "days since the last play"),
    "added": Field("number", lambda c, ctx: _days_since(c.added, ctx), "days since it was added"),
    "has_lyrics": Field("flag", lambda c, ctx: bool(ctx.lyrics.get(c.filename)), "yes/no"),
    "synced": Field("flag", lambda c, ctx: c.filename in ctx.synced, "yes/no: lyrics with line timing"),
    "has_cover": Field("flag", lambda c, ctx: ctx.tags_of(c).cover, "yes/no: embedded cover art"),
}.items():
    FIELDS.register(_name, _field)

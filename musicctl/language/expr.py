"""
Filter fields, and the check that turns a parsed filter into a test for one track.

`:` contains (equals for numbers), `=` / `!=` whole value, `~` regular expression,
`<` `<=` `>` `>=` numbers. A bare word matches the artist, title, album, genre or filename.
New fields register with `FIELDS.register(...)`. The syntax is in `parser.py`.
"""

from __future__ import annotations

import argparse
import operator
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Literal

from ..core.naming import fold
from ..errors import UnknownNameError
from ..registry import Registry
from .parser import parse_filter
from .syntax import And, Filter, Not, Source, Term, Text, Word

if TYPE_CHECKING:
    from ..smart.context import Candidate, EvalContext

type Value = str | float | bool


@dataclass(frozen=True)
class Field:
    """A filterable track property.

    Attributes:
        kind: Decides which operators and values are accepted.
        get: Reads the property of one track.
        help: One line for the reference.
        many: A track can have several; `get` gives one per line, and `=` and `~` are about each.
    """

    kind: Literal["text", "number", "flag"]
    get: Callable[[Candidate, EvalContext], Value]
    help: str
    many: bool = False


FIELDS: Registry[Field] = Registry("filter field", "musicctl.filter_fields")


Predicate = Callable[["Candidate", "EvalContext"], bool]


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


def field_name(text: str) -> str:
    """The registered spelling of a field: `Has-Lyrics` is `has_lyrics`."""
    return text.lower().replace("-", "_")


def _text_term(field: Field, op: str, value: str) -> Predicate:
    get = field.get
    if op == "~":
        pattern = re.compile(value, re.IGNORECASE | (re.MULTILINE if field.many else 0))
        return lambda c, ctx: pattern.search(str(get(c, ctx))) is not None
    want = fold(value)
    if op == ":":
        return lambda c, ctx: want in fold(str(get(c, ctx)))
    if field.many:
        return lambda c, ctx: (want in fold(str(get(c, ctx))).split("\n")) == (op == "=")
    return lambda c, ctx: (fold(str(get(c, ctx))) == want) == (op == "=")


def _number(text: str) -> float:
    """A number, or `m:ss` as seconds."""
    minutes, colon, seconds = text.partition(":")
    return float(int(minutes) * 60 + int(seconds)) if colon else float(text)


def _term(term: Term, source: Source) -> Predicate:
    """Check one condition against its field, and make the comparison."""
    name, op, raw = field_name(term.field.text), term.op, term.value.text
    at_op, at_value = (term.field.end, term.value.start), (term.value.start, term.value.end)
    try:
        field = FIELDS.get(name)
    except UnknownNameError as exc:
        raise source.error(str(exc), term.field.start, term.field.end, UnknownNameError) from None
    get = field.get
    if field.kind == "text":
        if op not in _TEXT_OPS:
            raise source.error(f"'{name}' is text: use one of {' '.join(_TEXT_OPS)}", *at_op)
        try:
            return _text_term(field, op, raw)
        except (re.error, OverflowError, RecursionError) as exc:
            raise source.error(f"Invalid pattern for '{name}': {exc}", *at_value) from exc
    if op == "~":
        raise source.error(f"'{name}' is not text: use : or =", *at_op)
    if field.kind == "flag" and (raw.lower() not in _FLAGS or op not in (":", "=", "!=")):
        raise source.error(f"'{name}' takes yes or no", *at_value)
    try:
        value = float(_FLAGS[raw.lower()]) if field.kind == "flag" else _number(raw)
    except (ValueError, OverflowError) as exc:
        raise source.error(f"'{name}' needs a number, got {raw!r}", *at_value) from exc
    compare = _COMPARE[op]
    return lambda c, ctx: compare(float(get(c, ctx)), value)


def _plain_text(c: Candidate, ctx: EvalContext) -> str:
    """What a word without a field is looked for in."""
    tags = ctx.tags_of(c)
    return f"{c.label} {c.filename} {tags.artist} {tags.title} {tags.album} {' '.join(tags.genres)}"


def check(node: Filter | None, source: Source) -> Predicate:
    """
    Turn a parsed filter into a test for one track (None matches everything).

    Raises:
        UsageError: Unknown field, or an operator or value the field does not support.
    """
    if node is None:
        return lambda c, ctx: True
    if isinstance(node, Term):
        return _term(node, source)
    if isinstance(node, Text):
        want = fold(node.word.text)
        return lambda c, ctx: want in fold(_plain_text(c, ctx))
    if isinstance(node, Not):
        inner = check(node.part, source)
        return lambda c, ctx: not inner(c, ctx)
    parts = [check(p, source) for p in node.parts]
    if isinstance(node, And):
        return lambda c, ctx: all(p(c, ctx) for p in parts)
    return lambda c, ctx: any(p(c, ctx) for p in parts)


def parse(text: str) -> Predicate:
    """
    The filter `text` as a test for one track (empty text matches everything).

    Raises:
        UsageError: On syntax errors, unknown fields and invalid values.
    """
    source = Source(text)
    return check(parse_filter(source), source)


_OPTION = "filter field "
"""No argument declared with `add_argument("--name")` can have such a dest."""


def add_field_options(p: argparse.ArgumentParser) -> None:
    """
    Accept every filter field as an option (`--genre pop`), except where `p` has its own.

    Call it last. Abbreviated options keep meaning the parser's own ones: `--l 5` stays `--limit 5`.
    """
    own = list(p._option_string_actions)
    for name, _field in FIELDS.items():
        option = f"--{name.replace('_', '-')}"
        if not any(o.startswith(option) for o in own):
            p.add_argument(
                option,
                dest=_OPTION + name,
                action="append",
                default=[],
                metavar="VALUE",
                help=argparse.SUPPRESS,
            )
    p.epilog = "Filter fields are options too, e.g. --genre pop --plays 0 (all fields: musicctl query)."
    find = p._get_option_tuples
    p._get_option_tuples = lambda option_string: [  # type: ignore[method-assign]
        found for found in find(option_string) if not found[0].dest.startswith(_OPTION)
    ]


def field_options(args: argparse.Namespace) -> Filter | None:
    """The filter given with `add_field_options`: every option must match."""
    terms = [
        Term(Word(dest.removeprefix(_OPTION)), ":", Word(value))
        for dest, values in vars(args).items()
        if dest.startswith(_OPTION)
        for value in values
    ]
    return And(tuple(terms)) if len(terms) > 1 else terms[0] if terms else None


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
    "genre": Field("text", lambda c, ctx: "\n".join(ctx.tags_of(c).genres), "genre", many=True),
    "file": Field("text", lambda c, ctx: c.filename, "filename in Tracks/"),
    "lyrics": Field("text", lambda c, ctx: ctx.lyrics.get(c.filename, ""), "lyrics text"),
    "playlist": Field(
        "text", lambda c, ctx: ctx.playlists_of(c), "name of a playlist containing it", many=True
    ),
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
    "liked": Field("flag", lambda c, ctx: c.filename in ctx.liked, "yes/no: in the playlist of liked songs"),
    "has_lyrics": Field("flag", lambda c, ctx: bool(ctx.lyrics.get(c.filename)), "yes/no"),
    "synced": Field("flag", lambda c, ctx: c.filename in ctx.synced, "yes/no: lyrics with line timing"),
    "has_cover": Field("flag", lambda c, ctx: ctx.tags_of(c).cover, "yes/no: embedded cover art"),
}.items():
    FIELDS.register(_name, _field)

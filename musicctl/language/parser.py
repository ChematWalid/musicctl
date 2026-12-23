"""
Tokens -> syntax tree, by recursive descent. The grammar is in SPEC.md, "The language".

What a name means for the grammar comes from its registry entry (`StageSyntax`); no stage, clause,
field or command is named here.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Protocol

from ..errors import UsageError
from .lexer import Lexer, Token
from .syntax import And, Call, Filter, Not, Or, Pipeline, Source, Term, Text, Word

MAX_DEPTH = 100
"""Parentheses and NOTs inside each other."""


class StageSyntax(Protocol):
    """What the parser must know about a stage."""

    @property
    def takes_filter(self) -> bool:
        """It is followed by a filter instead of arguments."""

    @property
    def takes_text(self) -> bool:
        """It is followed by text that only the stage understands."""

    @property
    def takes_clauses(self) -> bool:
        """Clauses may follow its arguments without `|`."""

    @property
    def clauses(self) -> tuple[str, ...]:
        """Phrases that call it as a clause."""


class Parser:
    """
    Reads one text; `stages` gives the grammar of each stage.

    Attributes:
        groups: Parentheses of a filter around the cursor.
        in_clauses: Whether a clause keyword ends arguments and filters here.
    """

    def __init__(self, source: Source, stages: Mapping[str, StageSyntax], pipeline: bool = True) -> None:
        self.source = source
        self.stages = stages
        self.lexer = Lexer(source, pipeline)
        self.pos = 0
        self.depth = 0
        self.groups = 0
        self.in_clauses = False
        phrases = {" ".join(c.lower().split()): name for name, s in stages.items() for c in s.clauses}
        self.phrases = phrases
        longest_first = sorted(phrases, key=len, reverse=True)
        words = "|".join(r"\s+".join(map(re.escape, p.split())) for p in longest_first)
        self.keyword = re.compile(rf"\s*({words or '(?!)'})(?=[\s|()]|;(?=\s|\Z)|\Z)", re.IGNORECASE)

    def _expected(self, what: str, token: Token) -> UsageError:
        found = "the end" if token.kind == "end" else f"'{self.lexer.text[token.start : token.end]}'"
        return self.source.error(f"Expected {what} but found {found}", token.start, token.end)

    def _enter(self, token: Token) -> None:
        self.pos = token.end
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise self.source.error("Too many levels of parentheses", token.start, token.end)

    def _condition(self) -> Token:
        return self.lexer.condition(self.pos, grouped=self.groups > 0)

    def _clause(self) -> Word | None:
        """The stage that the clause keyword at the cursor calls."""
        match = self.keyword.match(self.lexer.text, self.pos) if self.in_clauses and not self.groups else None
        if not match or (self.source.words and match.end() not in self.source.words.values()):
            return None
        return Word(self.phrases[" ".join(match[1].lower().split())], *match.span(1))

    def program(self) -> tuple[Pipeline, ...]:
        """pipeline (";" pipeline)* [";"]"""
        statements = [self.pipeline()]
        while (token := self.lexer.word(self.pos)).kind == ";":
            self.pos = token.end
            if self.lexer.word(self.pos).kind == "end":
                break
            statements.append(self.pipeline())
        if token.kind not in (";", "end"):
            raise self.source.error(f"Unexpected '{token.kind}'", token.start, token.end)
        return tuple(statements)

    def pipeline(self) -> Pipeline:
        """call ("|" call)*"""
        start = self.lexer.word(self.pos).start
        calls = self.call()
        while (token := self.lexer.word(self.pos)).kind == "|":
            self.pos = token.end
            calls += self.call(piped=True)
        return Pipeline(tuple(calls), start, self.pos)

    def call(self, piped: bool = False) -> list[Call]:
        """NAME body clause*; after `|`, a clause of several words also names its stage: `| sort by`."""
        token = self.lexer.word(self.lexer.skip(self.pos))
        if not isinstance(token.value, Word):
            raise self._expected("a stage or command", token)
        outer, self.in_clauses = self.in_clauses, piped
        clause = self._clause()
        first = clause if clause and clause.end > token.end else token.value
        self.pos = max(first.end, token.end)
        stage = self.stages.get(first.text)
        self.in_clauses = stage is not None and stage.takes_clauses
        calls = [self.body(first, stage)]
        while name := self._clause():
            self.pos = name.end
            calls.append(self.body(name, self.stages[name.text]))
        self.in_clauses = outer
        token = self.lexer.word(self.pos)
        if token.kind in ("word", "("):
            raise self.source.error(
                f"Nothing may follow the (...) of '{calls[-1].name.text}'", token.start, token.end
            )
        return calls

    def body(self, name: Word, stage: StageSyntax | None) -> Call:
        """What belongs to `name`: a filter, unparsed text, or WORD* ["(" pipeline ")"]."""
        start = self.pos
        if stage and stage.takes_filter:
            node = None
            if self.in_clauses or self.peek() not in ("END", ")"):
                node = self.either()
            return Call(name, filter=node, text=self.lexer.text[start : self.pos].strip())
        if stage and stage.takes_text:
            self.skip_text()
            return Call(name, text=self.lexer.text[start : self.pos].strip())
        args: list[Word] = []
        while not self._clause():
            token = self.lexer.word(self.pos)
            if token.kind == "(":
                self._enter(token)
                nested = self.pipeline()
                self.close(self.lexer.word(self.pos))
                return Call(name, tuple(args), input=nested)
            if not isinstance(token.value, Word):
                break
            args.append(token.value)
            self.pos = token.end
        return Call(name, tuple(args))

    def skip_text(self) -> None:
        """Move to the end of unparsed text, over balanced parentheses."""
        while (token := self.lexer.word(self.pos)).kind in ("word", "("):
            if token.kind == "word":
                self.pos = token.end
                continue
            self._enter(token)
            self.skip_text()
            while (token := self.lexer.word(self.pos)).kind in ("|", ";"):
                self.pos = token.end
                self.skip_text()
            self.close(token)

    def close(self, token: Token) -> None:
        """Pass the `)` that ends what `_enter` began."""
        if token.kind != ")":
            raise self._expected("')'", token)
        self.pos = token.end
        self.depth -= 1

    def filter(self) -> Filter | None:
        """A filter that is the whole text (None: empty)."""
        if self.peek() == "END":
            return None
        node = self.either()
        if self.peek() != "END":
            raise self.source.error("Unexpected ')'", self._condition().start)
        return node

    def peek(self) -> str:
        """Upper-cased keyword or parenthesis at the cursor ("" for conditions, "END" at the end)."""
        if self._clause():
            return "END"
        token = self._condition()
        if token.kind in ("end", "|", ";"):
            return "END"
        if isinstance(token.value, Word):
            word = "" if token.value.quoted else token.value.text.upper()
            return word if word in ("AND", "OR", "NOT") else ""
        return "" if token.value else token.kind

    def either(self) -> Filter:
        """both ("OR" both)*"""
        parts = [self.both()]
        while self.peek() == "OR":
            self.pos = self._condition().end
            parts.append(self.both())
        return parts[0] if len(parts) == 1 else Or(tuple(parts))

    def both(self) -> Filter:
        """negated (["AND"] negated)*"""
        parts = [self.negated()]
        while (kind := self.peek()) in ("AND", "NOT", "(", ""):
            if kind == "AND":
                self.pos = self._condition().end
            parts.append(self.negated())
        return parts[0] if len(parts) == 1 else And(tuple(parts))

    def negated(self) -> Filter:
        """ "NOT" negated | "(" either ")" | FIELD OP VALUE | WORD"""
        kind, token = self.peek(), self._condition()
        if kind in ("END", ")", "AND", "OR"):
            raise self._expected("a condition", token)
        if kind in ("NOT", "("):
            self._enter(token)
            if kind == "(":
                self.groups += 1
                inner = self.either()
                self.close(self._condition())
                self.groups -= 1
                return inner
            inner = self.negated()
            self.depth -= 1
            return Not(inner)
        self.pos = token.end
        if isinstance(token.value, Term):
            return token.value
        assert isinstance(token.value, Word)
        if not token.value.quoted and token.value.text[-1] in ":=<>~":
            raise self.source.error(
                f"'{token.value.text}' needs a value (quote it to search for the text)",
                token.start,
                token.end,
            )
        return Text(token.value)


def parse(source: Source, stages: Mapping[str, StageSyntax]) -> tuple[Pipeline, ...]:
    """
    The statements of a program.

    Raises:
        UsageError: On anything that is not in the grammar. Names are not checked here.
    """
    return Parser(source, stages).program()


def parse_filter(source: Source) -> Filter | None:
    """
    A filter outside a pipeline (None: empty, matches everything).

    Raises:
        UsageError: On syntax errors.
    """
    return Parser(source, {}, pipeline=False).filter()

"""
Syntax tree -> plan. Everything that can be wrong is found here, before anything runs: names, options,
values, filters, stages in the wrong place, and what needs a terminal where there is none.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..errors import UnknownNameError, UsageError
from ..language import expr
from ..language.parser import parse
from ..language.syntax import Call, Filter, Pipeline, Source
from ..registry import nearest
from .base import STAGES, RaisingParser, Stage

if TYPE_CHECKING:
    from ..commands.base import CommandSpec


@dataclass(frozen=True)
class Step:
    """One stage with its arguments. `filter` is what its options (`--genre pop`) or its filter select."""

    name: str
    stage: Stage
    args: argparse.Namespace
    filter: Filter | None = None
    keeps: expr.Predicate | None = None


@dataclass(frozen=True)
class PipelinePlan:
    """A statement that passes tracks from step to step; the pipeline in `(...)` comes first."""

    text: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class CommandPlan:
    """A statement that is one command."""

    text: str
    spec: CommandSpec
    args: argparse.Namespace


type Plan = PipelinePlan | CommandPlan


def check(
    source: Source, commands: Mapping[str, CommandSpec] | None = None, interactive: bool = True
) -> list[Plan]:
    """
    Parse a program and check every statement.

    Args:
        commands: Commands that may be used as statements, by name and alias.
        interactive: Whether a user is there; otherwise what needs one is refused.

    Raises:
        UsageError: For the first mistake, pointing at it.
    """
    checker = _Checker(source, commands or {}, interactive)
    return [checker.statement(p) for p in parse(source, dict(STAGES.items()))]


class _Checker:
    def __init__(self, source: Source, commands: Mapping[str, CommandSpec], interactive: bool) -> None:
        self.source = source
        self.commands = commands
        self.interactive = interactive
        self.stages = dict(STAGES.items())

    def statement(self, pipeline: Pipeline) -> Plan:
        """
        A pipeline or a command. Many names are both: a call that is alone is the stage if it can
        start a pipeline and accepts the arguments, else the command.
        """
        text = self.source.text[pipeline.start : pipeline.end].strip()
        [first, *more] = pipeline.calls
        spec, stage = self.commands.get(first.name.text), self.stages.get(first.name.text)
        if spec is None or more or first.input:
            return PipelinePlan(text, tuple(self.steps(pipeline)))
        wants_help = any(w.text in ("-h", "--help") for w in first.args)
        if stage and (wants_help or stage.kind not in ("filter", "action")):
            try:
                return PipelinePlan(text, tuple(self.steps(pipeline)))
            except UsageError:
                if self.refusal(first, spec):
                    raise
        elif stage and (why := self.refusal(first, spec)):
            raise self.error(first, f"{self.needs_tracks(first)}. As a command, {why}")
        return self.command(first, spec, text)

    def steps(self, pipeline: Pipeline) -> list[Step]:
        """The stages of a pipeline in the order they run."""
        steps: list[Step] = []
        for call in pipeline.calls:
            if call.name.text not in self.stages:
                raise self.unknown(call, alone=len(pipeline.calls) == 1 and not call.input)
            stage = self.stages[call.name.text]
            if call.input:
                if steps:
                    raise self.error(call, f"'{call.name.text}' gets input twice: from '|' and from '(...)'")
                steps = self.steps(call.input)
            step = self.step(call, stage, piped=bool(steps))
            if not steps and stage.kind in ("filter", "action"):
                raise self.error(call, self.needs_tracks(call))
            if steps and stage.kind == "source":
                raise self.error(call, f"'{call.name.text}' produces songs: it can only start a pipeline")
            waits = stage.interactive and not getattr(step.args, "background", False)
            if waits and not self.interactive:
                raise self.error(call, f"'{call.name.text}' needs a terminal; it is not available here")
            steps.append(step)
        return steps

    def step(self, call: Call, stage: Stage, piped: bool) -> Step:
        """One stage with its arguments parsed."""
        node = call.filter
        if stage.configure is None or stage.takes_filter:
            keeps = expr.check(node, self.source)
            args = argparse.Namespace(text=call.text, filter=keeps)
        else:
            parser = RaisingParser(prog=call.name.text, description=stage.help)
            stage.configure(parser)
            if stage.kind == "source":
                expr.add_field_options(parser)
            args = self.arguments(parser, call)
            node = expr.field_options(args)
            try:
                keeps = expr.check(node, Source(""))
            except UsageError as exc:
                raise self.blame(call, str(exc), type(exc)) from None
        args.piped = piped
        args.quoted = frozenset(w.text for w in call.args if w.quoted)
        selects = stage.kind == "source" and node is not None
        return Step(call.name.text, stage, args, node, keeps if selects else None)

    def command_arguments(self, call: Call, spec: CommandSpec) -> argparse.Namespace:
        """The arguments of a command. Global options belong to the whole program."""
        parser = RaisingParser(prog=spec.name, description=spec.help)
        spec.configure(parser)
        return self.arguments(parser, call)

    def refusal(self, call: Call, spec: CommandSpec) -> str:
        """Why `call` cannot be the command `spec` ("" if it can)."""
        try:
            self.command_arguments(call, spec)
        except UsageError as exc:
            return str(exc).partition(" (usage: ")[0]
        return ""

    def command(self, call: Call, spec: CommandSpec, text: str) -> CommandPlan:
        """
        A command that may run here, checked beyond its argument parser.

        A message of several lines points into a text of its own, such as that of `--where`.
        """
        args = self.command_arguments(call, spec)
        if spec.is_interactive(args) and not self.interactive:
            raise self.error(call, f"'{call.name.text}' needs a terminal; it is not available here")
        if spec.check:
            try:
                spec.check(args, self.interactive)
            except UsageError as exc:
                if "\n" in str(exc):
                    raise
                raise self.blame(call, str(exc), type(exc)) from None
        return CommandPlan(text, spec, args)

    def arguments(self, parser: argparse.ArgumentParser, call: Call) -> argparse.Namespace:
        """The words of `call` as `parser` understands them."""
        try:
            return parser.parse_args([w.text for w in call.args])
        except UsageError as exc:
            options = [str(c) for a in parser._actions for c in a.choices or ()]
            raise self.blame(call, str(exc), type(exc), [*options, *parser._option_string_actions]) from None

    def blame(
        self, call: Call, message: str, kind: type[UsageError], known: list[str] | None = None
    ) -> UsageError:
        """
        `message` with the word of `call` it is about.

        argparse tells that only in its text, where it quotes a bad value and names a bad option.
        """
        about, usage, rest = message.partition(" (usage: ")
        unknown = about.partition("unrecognized arguments: ")[2]
        named = set(re.split(r"[\s/:]+", about))
        wrong = (
            next((w for w in call.args if unknown and unknown.startswith(w.text)), None)
            or next((w for w in call.args if repr(w.text) in about), None)
            or next((w for w in call.args if repr(w.text.partition("=")[2]) in about and "=" in w.text), None)
            or next((w for w in call.args if w.text in named and w.text.startswith("-")), None)
        )
        if wrong is None:
            return self.source.error(message, call.name.start, call.name.end, kind)
        is_name = "invalid choice" in about or wrong.text.startswith("--")
        hint = nearest(wrong.text.partition("=")[0], known or []) if is_name else ""
        hint = "" if f"{wrong.text!r}?" in hint else hint
        return self.source.error(f"{about}{hint}{usage}{rest}", wrong.start, wrong.end, kind)

    def unknown(self, call: Call, alone: bool) -> UsageError:
        """Why the name of `call` cannot be used here."""
        name = call.name.text
        if name in self.commands:
            return self.error(call, f"'{name}' is a command, not a stage: separate it with ';'")
        known = {*self.stages, *(self.commands if alone else ())}
        what = "stage or command" if alone and self.commands else "pipeline stage"
        message = f"Unknown {what} {name!r}{nearest(name, known)} (known: {', '.join(sorted(known))})"
        return self.source.error(message, call.name.start, call.name.end, UnknownNameError)

    def needs_tracks(self, call: Call) -> str:
        """Why a filter or action cannot come first."""
        return f"'{call.name.text}' needs songs: start with a source such as 'list Liked'"

    def error(self, call: Call, message: str) -> UsageError:
        """A mistake about the stage or command itself."""
        return self.source.error(message, call.name.start, call.name.end)

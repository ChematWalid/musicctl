"""A checked program as data and as readable text (`musicctl query --explain`)."""

from __future__ import annotations

import argparse
from typing import Any

from ..language.expr import field_name
from ..language.syntax import And, Filter, Not, Term, Text
from .checker import CommandPlan, Plan, Step

INTERNAL = ("piped", "quoted", "text", "filter")


def _filter(node: Filter) -> dict[str, Any]:
    if isinstance(node, Term):
        return {"field": field_name(node.field.text), "op": node.op, "value": node.value.text}
    if isinstance(node, Text):
        return {"word": node.word.text}
    if isinstance(node, Not):
        return {"not": _filter(node.part)}
    return {"and" if isinstance(node, And) else "or": [_filter(p) for p in node.parts]}


def _arguments(args: argparse.Namespace, hidden: tuple[str, ...] = ()) -> dict[str, Any]:
    """The declared arguments (those of filter options are shown as a filter)."""
    return {k: v for k, v in vars(args).items() if k not in hidden and k.isidentifier()}


def _step(step: Step) -> dict[str, Any]:
    found = {"stage": step.name, "kind": step.stage.kind, "args": _arguments(step.args, INTERNAL)}
    if step.stage.takes_text:
        found["text"] = step.args.text
    return found | ({"filter": _filter(step.filter)} if step.filter else {})


def as_data(plans: list[Plan]) -> list[dict[str, Any]]:
    """One object per statement."""
    return [
        {"statement": p.text, "command": p.spec.name, "mutates": p.spec.mutates, "args": _arguments(p.args)}
        if isinstance(p, CommandPlan)
        else {"statement": p.text, "stages": [_step(s) for s in p.steps]}
        for p in plans
    ]


def _filter_lines(node: dict[str, Any], indent: str) -> list[str]:
    if "field" in node:
        return [f"{indent}{node['field']} {node['op']} {node['value']!r}"]
    [(name, value)] = node.items()
    if name == "word":
        return [f"{indent}word {value!r}"]
    parts = value if isinstance(value, list) else [value]
    return [f"{indent}{name}", *(line for p in parts for line in _filter_lines(p, indent + "  "))]


def _argument_text(args: dict[str, Any]) -> str:
    given = {k: v for k, v in args.items() if v not in (None, False, "", [])}
    return "".join(f" {k}={v if isinstance(v, int | float) else repr(v)}" for k, v in given.items())


def as_text(statements: list[dict[str, Any]]) -> str:
    """The result of `as_data` as an indented tree."""
    lines = []
    for number, s in enumerate(statements, start=1):
        if "command" in s:
            lines.append(f"{number}. command {s['command']}{_argument_text(s['args'])}")
            continue
        lines.append(f"{number}. pipeline")
        for step in s["stages"]:
            text = f" {step['text']!r}" if "text" in step else ""
            lines.append(f"   {step['kind']} {step['stage']}{_argument_text(step['args'])}{text}")
            if "filter" in step:
                lines += _filter_lines(step["filter"], "     ")
    return "\n".join(lines)

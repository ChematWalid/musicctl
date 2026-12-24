"""Finds the errors and warnings in the code that lead the user nowhere: they have no action."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterator
from inspect import get_annotations
from pathlib import Path

import musicctl.commands  # noqa: F401
from musicctl.errors import MusicctlError

CODE = Path(__file__).parent.parent / "musicctl"
LOGGED = {"log.error", "log.warning"}

type Place = tuple[str, str]
"""The file, and the function in it."""


def _with_action(kind: type[MusicctlError] = MusicctlError) -> set[str]:
    has_folder = any("folder" in get_annotations(it) for it in kind.__mro__)
    own = {kind.__name__} if kind.action or has_folder else set()
    return own.union(*(_with_action(it) for it in kind.__subclasses__()))


LEADS_ON = _with_action()
"""Errors that always have the same action, or name the folder of the file that they are about."""


def _told(node: ast.AST) -> ast.Call | None:
    """The call that makes an error or a warning, if `node` tells one."""
    if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
        return node.exc
    if isinstance(node, ast.Call) and ast.unparse(node.func) in LOGGED:
        return node
    return None


def _leads_nowhere(call: ast.Call) -> bool:
    return ast.unparse(call.func) not in LEADS_ON and not any(
        k.arg in ("action", "extra") for k in call.keywords
    )


def _in(node: ast.AST, function: str = "") -> Iterator[tuple[str, ast.Call]]:
    for child in ast.iter_child_nodes(node):
        name = child.name if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef) else function
        if (call := _told(child)) and _leads_nowhere(call):
            yield name, call
        yield from _in(child, name)


def without_action() -> dict[Place, list[ast.Call]]:
    """Each place with what it tells without an action."""
    found: dict[Place, list[ast.Call]] = {}
    for path in sorted(CODE.rglob("*.py")):
        for function, call in _in(ast.parse(path.read_text(encoding="utf-8"))):
            found.setdefault((path.relative_to(CODE).as_posix(), function or "-"), []).append(call)
    return found


def counted() -> Counter[Place]:
    """How many there are in each place."""
    return Counter({place: len(calls) for place, calls in without_action().items()})

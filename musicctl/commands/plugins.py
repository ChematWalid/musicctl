"""`musicctl plugins`: what was loaded from the user's plugin directory."""

from __future__ import annotations

import argparse

from ..errors import EXIT_PARTIAL
from .base import CommandSpec, Context, register

STATES = {
    "loaded": "",
    "missing": " (does not exist)",
    "off": " (switched off: [plugins] enabled = false)",
    "refused": " (refused)",
}


def configure(p: argparse.ArgumentParser) -> None:
    """`plugins` has no arguments of its own."""


def run(ctx: Context) -> int:
    """
    Execute `plugins`. Returns 1 when a plugin was refused or failed.

    `plugins` is imported here, since it imports the registries of every package.
    """
    from ..plugins import loaded_plugins

    found = loaded_plugins()
    lines = [f"{found.directory}{STATES[found.state]}"]
    if found.problem:
        lines.append(f"  ✗ {found.problem}")
    for f in found.files:
        adds = "; ".join(f"{kind}: {', '.join(names)}" for kind, names in f.adds.items())
        lines.append(f"  ✗ {f.path.name}  {f.problem}" if f.problem else f"  ✓ {f.path.name}  {adds or '-'}")
    if found.state == "loaded" and not found.files:
        lines.append("  no plugins")
    payload = {
        "directory": str(found.directory),
        "state": found.state,
        "problem": found.problem,
        "files": [{"file": f.path.name, "problem": f.problem, "adds": f.adds} for f in found.files],
    }
    ctx.out.emit(payload, "\n".join(lines))
    return EXIT_PARTIAL if found.problems else 0


COMMAND = register(
    CommandSpec(
        "plugins",
        "Show the user plugins and what they add",
        configure,
        run,
        mutates=False,
        without_library=("*",),
    )
)

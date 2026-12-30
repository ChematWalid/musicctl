"""`musicctl activity`: what musicctl did, from the GUI, the terminal and timers."""

from __future__ import annotations

import argparse
from dataclasses import asdict

from ..actions import with_command
from ..core.activity import ActivityLog, Entry
from ..errors import UsageError
from ..ops.bring_batch import with_states
from ..platform.programs import command_line
from ..ui.plural import count
from .base import CommandSpec, Context, register

STATES = {"back": "They are in the library again.", "gone": "They are deleted for good."}
"""What became of songs that went, when they cannot come back any more."""


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `activity`."""
    p.add_argument("-l", "--limit", type=int, default=50, help="How many of the newest runs (default: 50)")


def describe(entry: Entry) -> str:
    """One line for people, and more for songs that went, see `with_states`."""
    more = entry.error or entry.summary
    when = entry.at[:16].replace("T", " ")
    missing = f", {count(entry.missing, 'song')} missing" if entry.missing else ""
    line = f"{when}  {entry.state:<9} {entry.origin:<8} {entry.title} ({entry.seconds:.0f} s{missing})"
    lines = [with_command(f"{line}: {more}" if more else line, entry.action)]
    for gone in entry.removed:
        lines.append(f"    Went with {gone['playlist']}: {', '.join(gone['songs'])}")
        if gone["state"] == "trash":
            way = command_line(["musicctl", "undo", "--batch", gone["batch"]])
            lines.append(f"    To bring them back: {way}")
        elif gone["state"]:
            lines.append(f"    {STATES[gone['state']]}")
    return "\n".join(lines)


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for a limit below 1."""
    if args.limit < 1:
        raise UsageError("--limit must be at least 1.")


def run(ctx: Context) -> int:
    """Execute `activity`."""
    check(ctx.args)
    entries = ActivityLog(ctx.cfg.state_dir).entries(ctx.args.limit)
    found = [with_states(ctx.cfg, entry) for entry in entries]
    ctx.out.emit([asdict(e) for e in found], "\n".join(map(describe, found)) or "Nothing recorded yet.")
    return 0


COMMAND = register(
    CommandSpec(
        "activity",
        "Show what musicctl did: changes, downloads, syncs and logins from every place",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        check=check,
    )
)

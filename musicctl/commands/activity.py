"""`musicctl activity`: what musicctl did, from the GUI, the terminal and timers."""

from __future__ import annotations

import argparse
from dataclasses import asdict

from ..core.activity import ActivityLog, Entry
from ..errors import UsageError
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `activity`."""
    p.add_argument("-l", "--limit", type=int, default=50, help="How many of the newest runs (default: 50)")


def describe(entry: Entry) -> str:
    """One line for people."""
    more = entry.error or entry.summary
    when = entry.at[:16].replace("T", " ")
    line = f"{when}  {entry.state:<9} {entry.origin:<8} {entry.title} ({entry.seconds:.0f} s)"
    return f"{line}: {more}" if more else line


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for a limit below 1."""
    if args.limit < 1:
        raise UsageError("--limit must be at least 1.")


def run(ctx: Context) -> int:
    """Execute `activity`."""
    check(ctx.args)
    found = ActivityLog(ctx.cfg.state_dir).entries(ctx.args.limit)
    ctx.out.emit([asdict(e) for e in found], "\n".join(map(describe, found)) or "Nothing recorded yet.")
    return 0


COMMAND = register(
    CommandSpec(
        "activity",
        "Show what musicctl did: changes, downloads, syncs and logins from every place",
        configure,
        run,
        mutates=False,
        check=check,
    )
)

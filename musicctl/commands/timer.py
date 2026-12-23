"""`musicctl timer`: let systemd run musicctl regularly."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime

from ..errors import UsageError
from ..services.timers import TIMERS, TimerStatus, disable, enable, status
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `timer`."""
    p.add_argument(
        "action", choices=["enable", "disable", "status"], help="status: when it runs next, and how it went"
    )
    p.add_argument("name", choices=tuple(TIMERS), help="daily: make the recommendation playlist of the day")
    p.add_argument("--at", metavar="HH:MM", help="enable: time of day (default: soon after midnight)")


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for `--at` without `enable`."""
    if args.at is not None and args.action != "enable":
        raise UsageError("--at goes with `timer enable`.")


def describe(now: TimerStatus) -> str:
    """The status for people."""
    if not now.enabled:
        return f"{now.name}: off"

    def when(text: str | None) -> str:
        return f"{datetime.fromisoformat(text):%a %d %b %H:%M}" if text else "not known"

    lines = [f"{now.name}: on, next {when(now.next)}"]
    if now.last:
        lines.append(f"last {when(now.last)}: " + {True: "done", False: "failed", None: "running"}[now.ok])
    return "\n".join(lines)


def run(ctx: Context) -> int:
    """Execute `timer`."""
    args = ctx.args
    check(args)
    if args.action == "status" or ctx.dry_run:
        now = status(args.name)
    elif args.action == "enable":
        now = enable(ctx.cfg, args.name, args.at)
    else:
        now = disable(args.name)
    ctx.out.emit(asdict(now), describe(now))
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" for `status`)."""
    names = {"enable": "Turn on", "disable": "Turn off"}
    return f"{names[args.action]} the {args.name} timer" if args.action in names else ""


COMMAND = register(
    CommandSpec(
        "timer",
        "Run musicctl regularly with systemd, e.g. for the daily recommendations",
        configure,
        run,
        mutates=False,
        title=title,
        check=check,
    )
)

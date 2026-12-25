"""`musicctl timer`: let the system run musicctl regularly, or all the time."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime

from ..core.config import MusicConfig
from ..errors import MusicctlError, NoTimersError, UsageError
from ..services.timers import TIMERS, TimerStatus, disable, enable, status, where_to_look
from ..updates.mode import SETTING
from ..updates.mode import TIMER as BY_SETTING
from .base import CommandSpec, Context, register

ALL = "all"
STEADY = [name for name, timer in TIMERS.items() if timer.lock]


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `timer`."""
    p.add_argument(
        "action", choices=["enable", "disable", "status"], help="status: when it runs next, and how it went"
    )
    p.add_argument(
        "name",
        choices=(*TIMERS, ALL),
        help="daily: make the recommendation playlist of the day; watch: count what players play, all the time; "
        "phone: the same as `phone on`; update: only its status, as the setting `update.mode` turns it on and off; "
        "all: each of them, for disable",
    )
    p.add_argument("--at", metavar="HH:MM", help="enable: time of day (default: soon after midnight)")


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for `--at` without `enable`, `all` without `disable`, and what only a setting does."""
    if args.at is not None and args.action != "enable":
        raise UsageError("--at goes with `timer enable`.")
    if args.name == ALL and args.action != "disable":
        raise UsageError("all goes with `timer disable`.")
    if args.name == BY_SETTING and args.action != "status":
        raise UsageError(f"The setting `{SETTING}` turns it on and off.", action="edit_settings")


def _steady(cfg: MusicConfig, now: TimerStatus) -> str:
    state = f"{now.name}: {'on' if now.enabled else 'off'}"
    if now.elsewhere:
        return f"{state}, but one that you started yourself runs"
    if now.enabled and not now.ok:
        return f"{state}, but not running: {where_to_look(cfg, now.name)}"
    return state


def describe(cfg: MusicConfig, now: TimerStatus) -> str:
    """The status for people."""
    if now.name in STEADY:
        return _steady(cfg, now)
    if not now.enabled:
        return f"{now.name}: off"

    def when(text: str | None) -> str:
        return f"{datetime.fromisoformat(text):%a %d %b %H:%M}" if text else "not known"

    lines = [f"{now.name}: on, next {when(now.next)}"]
    if now.last:
        went = now.nothing_yet or {True: "done", False: "failed", None: "running"}[now.ok]
        lines.append(f"last {when(now.last)}: {went}")
    return "\n".join(lines)


def run(ctx: Context) -> int:
    """Execute `timer`."""
    args = ctx.args
    check(args)
    if args.name == ALL:
        return _disable_all(ctx)
    if args.action == "status" or ctx.dry_run:
        try:
            now = status(ctx.cfg, args.name)
        except NoTimersError:
            ctx.out.data = asdict(TimerStatus(args.name, enabled=False, possible=False))
            raise
    elif args.action == "enable":
        now = enable(ctx.cfg, args.name, args.at)
    else:
        now = disable(ctx.cfg, args.name)
    ctx.out.emit(asdict(now), describe(ctx.cfg, now))
    return 0


def _disable_all(ctx: Context) -> int:
    """One that the system refuses keeps none of the others on."""
    change = status if ctx.dry_run else disable
    found, refused = [], []
    for name in TIMERS:
        try:
            found.append(change(ctx.cfg, name))
        except MusicctlError as exc:
            refused.append(exc)
    ctx.out.emit([asdict(now) for now in found], "\n".join(describe(ctx.cfg, now) for now in found))
    if refused:
        told = dict.fromkeys(map(str, refused))
        raise refused[0] if len(told) == 1 else MusicctlError("\n".join(told))
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" for `status`)."""
    names = {"enable": "Turn on", "disable": "Turn off"}
    whats = {"watch": "the counting of what is played", "phone": "the music for the phone", ALL: "all timers"}
    what = whats.get(args.name, f"the {args.name} timer")
    return f"{names[args.action]} {what}" if args.action in names else ""


COMMAND = register(
    CommandSpec(
        "timer",
        "Let the system run musicctl: daily recommendations, counting what you play",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        without_settings=("disable", "status"),
        title=title,
        check=check,
    )
)

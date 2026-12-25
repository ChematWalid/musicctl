"""`musicctl phone`: the songs and playlists of this computer in a music app on the phone."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from ..errors import MusicctlError, NoTimersError, UsageError
from ..phone.running import serve
from ..services import phone
from .base import CommandSpec, Context, register

ANYWHERE = "`tailscale serve --bg {port}` brings it to your phone, encrypted, wherever you are, and says the address to type there."
AT_HOME = (
    "Only in a network that is yours: this way is not encrypted, so in any other one somebody can overhear the "
    "login and use it again."
)


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `phone`."""
    p.add_argument(
        "action",
        choices=["on", "off", "status", "password", "serve"],
        help="on: the system keeps it running; password: make a new one and show it; serve: answer until stopped",
    )
    p.add_argument(
        "--wait", action="store_true", help="serve: when it runs already, take over as soon as that ends"
    )


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for `--wait` without `serve`."""
    if args.wait and args.action != "serve":
        raise UsageError("--wait goes with `phone serve`.")


def describe(now: dict[str, Any], port: int) -> str:
    """The status for people."""
    state = "on" if now["on"] else "off"
    if now["running"] and not now["on"]:
        state += ", but one that you started yourself runs"
    elif now["on"] and not now["running"]:
        state += ", but not running: `musicctl phone serve` in a terminal says why"
    where = ", ".join(now["addresses"]) or "no network at home was found"
    seen = now["last_seen"]
    lines = [
        f"Phone: {state}",
        f"Address: {where}",
        AT_HOME if now["reach"] == "home" else ANYWHERE.format(port=port),
        f"User: {now['user']}",
        "Password: it is shown when it is made: `musicctl phone password` makes a new one",
        f"Last login: {seen['at']}, {seen['app']}" if seen else "No app has logged in yet.",
    ]
    return "\n".join(lines)


def _status(ctx: Context) -> int:
    now = phone.status(ctx.cfg)
    ctx.out.emit(now, describe(now, phone.settings(ctx.cfg).port))
    return 0


def _switch(turn: Callable[[Any], None]) -> Callable[[Context], int]:
    def run(ctx: Context) -> int:
        if not ctx.dry_run:
            try:
                turn(ctx.cfg)
            except NoTimersError:
                ctx.out.data = phone.status(ctx.cfg)
                raise
        return _status(ctx)

    return run


def _password(ctx: Context) -> int:
    if ctx.dry_run:
        raise UsageError("A new password would take the place of the old one. Nothing was changed.")
    made = phone.new_password(ctx.cfg)
    text = f"User: {made['user']}\nPassword: {made['password']}\nApps that have the old one have to get this one."
    ctx.out.emit(made, text)
    return 0


def _serve(ctx: Context) -> int:
    if ctx.dry_run:
        raise MusicctlError("There is nothing to try: `phone serve` only answers. Nothing was started.")
    serve(ctx.cfg, ctx.args.wait)
    return 0


ACTIONS: dict[str, Callable[[Context], int]] = {
    "on": _switch(phone.turn_on),
    "off": _switch(phone.turn_off),
    "status": _status,
    "password": _password,
    "serve": _serve,
}


def run(ctx: Context) -> int:
    """Execute `phone`."""
    check(ctx.args)
    return ACTIONS[ctx.args.action](ctx)


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run. A new password is in no log, so neither is that run."""
    return {"on": "Turn on the music for the phone", "off": "Turn off the music for the phone"}.get(
        args.action, ""
    )


COMMAND = register(
    CommandSpec(
        "phone",
        "Your songs and playlists in a music app on the phone",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        without_settings=("off",),
        interactive=("password", "serve"),
        title=title,
        check=check,
    )
)

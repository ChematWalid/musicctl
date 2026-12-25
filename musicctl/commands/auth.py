"""`musicctl auth`: log in to and out of Spotify, YouTube Music (browser headers) or Last.fm."""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..actions import login, with_command
from ..core.service_names import NAMES
from ..download.spotdl_env import find_spotdl
from ..errors import UsageError
from ..history import lastfm
from ..services import ytmusic
from ..services.accounts import ACCOUNTS, AccountStatus, account_status, log_out
from ..sources.spotify import auth as spotify
from .base import CommandSpec, Context, register

YTMUSIC_STEPS = (
    "Open https://music.youtube.com in a browser where you are logged in. In the developer tools (F12), "
    "tab Network, click a POST request named 'browse' and copy its request headers. "
    "Then give the copied text to `musicctl auth ytmusic --finish`."
)
SPOTIFY_STEPS = (
    "Open the URL and approve access. The browser then shows an error page, because nothing answers at "
    "http://127.0.0.1:9900/. Give the whole address of that page to `musicctl auth spotify --finish`."
)
LASTFM_STEPS = "Open the URL, approve access, then run `musicctl auth lastfm --finish`."


class _Finish(argparse.Action):
    """`--finish [VALUE]`: chooses the action and keeps its value."""

    def __call__(self, parser: Any, namespace: argparse.Namespace, values: Any, option: Any = None) -> None:
        namespace.action, namespace.value = "finish", values or ""


class _Service(argparse.Action):
    """The service; `status` is an action on all of them."""

    def __call__(self, parser: Any, namespace: argparse.Namespace, values: Any, option: Any = None) -> None:
        namespace.service = values
        if values == "status" and namespace.action == "login":
            namespace.action = "status"


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `auth`. `serve` refuses the action "login"."""
    p.add_argument(
        "service",
        choices=[*ACCOUNTS, "status"],
        action=_Service,
        help="Service to log in to; status: show every login",
    )
    p.set_defaults(action="login", value="")
    step = p.add_mutually_exclusive_group()
    step.add_argument(
        "--start",
        action="store_const",
        const="start",
        dest="action",
        help="Step 1 of a login without a terminal: print the URL to open or what to do",
    )
    step.add_argument(
        "--finish",
        action=_Finish,
        nargs="?",
        metavar="VALUE",
        help="Step 2; spotify: the address the browser was sent to, ytmusic: the copied request headers "
        "(without VALUE, read from stdin), lastfm: nothing",
    )
    step.add_argument(
        "--logout", action="store_const", const="logout", dest="action", help="Delete the saved login"
    )
    p.add_argument("--check", action="store_true", help="status: ask the services (default: no network)")
    source = p.add_mutually_exclusive_group()
    source.add_argument(
        "--clipboard", action="store_true", help="ytmusic: read the copied request headers from the clipboard"
    )
    source.add_argument(
        "--headers-file", type=Path, metavar="FILE", help="ytmusic: read the request headers from FILE"
    )


def _start(ctx: Context) -> int:
    if ctx.args.service == "ytmusic":
        find_spotdl()
        ctx.out.emit({"instructions": YTMUSIC_STEPS}, YTMUSIC_STEPS)
        return 0
    url, steps = (
        (spotify.start_auth(ctx.cfg), SPOTIFY_STEPS)
        if ctx.args.service == "spotify"
        else (lastfm.start_auth(ctx.cfg), LASTFM_STEPS)
    )
    ctx.out.emit({"url": url, "instructions": steps}, f"{steps}\n{url}")
    return 0


def _finish(ctx: Context) -> int:
    """What is read from stdin becomes an argument, so that the activity log knows the secret."""
    service = ctx.args.service
    if service == "lastfm":
        user = lastfm.finish_auth(ctx.cfg)
        ctx.out.emit({"user": user}, f"Last.fm authorised for {user}.")
        return 0
    value = ctx.args.value.strip()
    if not value:
        if sys.stdin.isatty():
            print("Paste the text, then press Enter and Ctrl-D.", file=sys.stderr)
        value = ctx.args.value = sys.stdin.read().strip()
    if not value:
        raise UsageError("Nothing to finish with: no text was given.", action=login(service))
    if service == "spotify":
        spotify.finish_auth(ctx.cfg, value)
    else:
        ytmusic.finish_auth(ctx.cfg, value)
    ctx.out.emit({"ok": True}, f"Logged in to {NAMES[service]}.")
    return 0


def _line(found: AccountStatus) -> str:
    who = f" as {found.account}" if found.account else ""
    state = "saved, not confirmed" if found.state == "connected" and not found.confirmed else found.state
    text = f"{found.service:<8} {state}{who}{f' ({found.detail})' if found.detail else ''}"
    return with_command(text, found.action)


def _status(ctx: Context) -> int:
    found = [account_status(ctx.cfg, service, ctx.args.check) for service in ACCOUNTS]
    ctx.out.emit([asdict(x) for x in found], "\n".join(map(_line, found)))
    return 0


def _logout(ctx: Context) -> int:
    service = ctx.args.service
    found = account_status(ctx.cfg, service) if ctx.dry_run else log_out(ctx.cfg, service)
    ctx.out.emit({"service": service, "state": found.state}, _line(found))
    return 0


def run(ctx: Context) -> int:
    """Execute `auth`."""
    args = ctx.args
    if (args.service == "status") != (args.action == "status") or (args.check and args.action != "status"):
        raise UsageError("Use `auth status [--check]`, or name a service to log in to or out of.")
    if args.action != "login" and (args.clipboard or args.headers_file):
        raise UsageError("--clipboard and --headers-file log in at once; leave out the other options.")
    if args.action == "status":
        return _status(ctx)
    if args.action == "logout":
        return _logout(ctx)
    if ctx.dry_run:
        raise UsageError("A login cannot be tried. Nothing was changed.")
    if args.action == "finish":
        return _finish(ctx)
    if args.action == "start" or args.service == "lastfm":
        return _start(ctx)
    if args.service == "spotify":
        return spotify.run_auth(find_spotdl(), ctx.cfg)
    ytmusic.run_auth(ctx.cfg, headers_file=args.headers_file, from_clipboard=args.clipboard)
    ctx.out.emit({"ok": True}, f"Logged in to {NAMES['ytmusic']}.")
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run."""
    name = NAMES.get(args.service, "")
    texts = {
        "login": f"Log in to {name}",
        "start": f"Begin to log in to {name}",
        "finish": f"Log in to {name}",
        "logout": f"Log out of {name}",
    }
    return texts.get(args.action, "") if name else ""


COMMAND = register(
    CommandSpec(
        "auth",
        "Log in to Spotify, YouTube Music or Last.fm, log out, or show the logins",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        interactive=("login",),
        title=title,
        secrets=lambda args: [args.value],
    )
)

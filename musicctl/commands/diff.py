"""`musicctl diff`: compare two playlists, or a playlist with its copy on a service."""

from __future__ import annotations

import argparse

from ..errors import UsageError
from ..ops.pull import compare
from ..ops.transform import diff
from ..remotes import REMOTES
from .base import CommandSpec, Context, register
from .pull import describe


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `diff`."""
    p.add_argument("first", help="First playlist")
    p.add_argument("second", nargs="?", default="", help="Second playlist")
    p.add_argument(
        "--remote",
        default="",
        metavar="SERVICE",
        help=f"Compare with the copy on a service: {', '.join(REMOTES.names())}",
    )


def run(ctx: Context) -> int:
    """Execute `diff`."""
    if bool(ctx.args.second) == bool(ctx.args.remote):
        raise UsageError("Name a second playlist, or a service with --remote.")
    if ctx.args.remote:
        ctx.store.load_required(ctx.store.resolve(ctx.args.first))
        changes = compare(ctx.store, ctx.args.remote, ctx.args.first)
        ctx.out.emit(changes.payload(), describe(changes))
        return 0
    res = diff(ctx.store, ctx.args.first, ctx.args.second)
    lines = [
        f"Shared: {len(res['shared'])}",
        f"Only in {ctx.args.first}: {len(res['only_first'])}",
        f"Only in {ctx.args.second}: {len(res['only_second'])}",
    ]
    ctx.out.emit(res, "\n".join(lines))
    return 0


COMMAND = register(
    CommandSpec(
        "diff",
        "Compare two playlists, or a playlist with its copy on a service (--remote)",
        configure,
        run,
        mutates=False,
    )
)

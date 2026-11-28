"""`musicctl diff`: compare two playlists."""

from __future__ import annotations

import argparse

from ..ops.transform import diff
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `diff`."""
    p.add_argument("first", help="First playlist")
    p.add_argument("second", help="Second playlist")


def run(ctx: Context) -> int:
    """Execute `diff`."""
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
        "diff", "Compare shared and unique tracks between two playlists", configure, run, mutates=False
    )
)

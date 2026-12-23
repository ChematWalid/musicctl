"""`musicctl shuffle`: shuffle a playlist in place or into another playlist."""

from __future__ import annotations

import argparse

from ..ops.transform import shuffle
from ..ui.plural import count
from .args import add_no_refresh
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `shuffle`."""
    p.add_argument("playlist", help="Source playlist name")
    p.add_argument(
        "-o",
        "--out",
        "--into",
        default="",
        metavar="DEST",
        help="Optional destination playlist name (created if missing; default: in-place)",
    )
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `shuffle`."""
    target = ctx.args.out or ctx.args.playlist
    res = shuffle(ctx.store, ctx.args.playlist, dest=ctx.args.out, dry_run=ctx.dry_run)
    ctx.refresh([target])
    ctx.out.emit({"playlist": target, **res}, f"Shuffled '{target}' ({count(res['tracks'], 'song')}).")
    return 0


COMMAND = register(
    CommandSpec(
        "shuffle",
        "Shuffle a playlist in-place or into a new playlist",
        configure,
        run,
        title=lambda args: f"Shuffle {args.playlist}",
    )
)

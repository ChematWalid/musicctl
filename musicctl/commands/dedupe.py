"""`musicctl dedupe`: remove repeated tracks from playlists."""

from __future__ import annotations

import argparse

from ..ops.transform import dedupe
from ..ui.plural import count
from .args import add_no_refresh
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `dedupe`."""
    p.add_argument("playlists", nargs="+", metavar="NAME", help="Playlists to deduplicate")
    p.add_argument(
        "--keep",
        choices=["first", "last"],
        default="first",
        help="Keep first or last occurrence (default: first)",
    )
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `dedupe`."""
    results = {
        pl: dedupe(ctx.store, pl, keep=ctx.args.keep, dry_run=ctx.dry_run) for pl in ctx.args.playlists
    }
    ctx.refresh([pl for pl, r in results.items() if r["removed"] > 0])
    lines = [
        f"{pl}: removed {count(r['removed'], 'duplicate')} ({r['before']} -> {r['after']})"
        for pl, r in results.items()
    ]
    ctx.out.emit(results, "\n".join(lines))
    return 0


COMMAND = register(
    CommandSpec(
        "dedupe",
        "Remove duplicate tracks from playlists",
        configure,
        run,
        title=lambda args: f"Remove duplicates from {', '.join(args.playlists)}",
    )
)

"""`tarab merge`: add whole playlists into target playlists."""

from __future__ import annotations

import argparse

from ..core.adding import position_for_new
from ..ops.duplicates import DuplicatePolicy
from ..ops.transform import merge
from ..ui.prompt import ask_duplicate_policy
from .args import add_dup_flags, add_no_pin, add_no_refresh, add_position, add_target_playlists, dup_mode
from .base import CommandSpec, Context, register


def run_merge(ctx: Context, sources: list[str], destinations: list[str], policy: DuplicatePolicy) -> int:
    """Merge `sources` into each destination, refresh sinks, and report counts (shared with `add`)."""
    args = ctx.args
    destinations = list(dict.fromkeys(map(ctx.store.resolve, destinations)))
    results = {
        dest: merge(
            ctx.store,
            sources,
            dest,
            position=position_for_new(ctx.cfg, args.at),
            dup_mode=policy,
            pin=not args.no_pin,
            dry_run=ctx.dry_run,
            resolver=ask_duplicate_policy,
        )
        for dest in destinations
    }
    ctx.refresh(destinations)
    lines = [
        f"{dest}: added {r['added']}, skipped {r['skipped']} (total {r['total']})"
        for dest, r in results.items()
    ]
    ctx.out.emit({"sources": sources, "results": results}, "\n".join(lines))
    return 0


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `merge`."""
    p.add_argument("sources", nargs="+", metavar="SRC", help="Source playlists")
    add_target_playlists(p, required=True, help_text="Target playlists", metavar="DEST")
    add_position(p, "Position: 'start', 'end', or 1-based index")
    add_dup_flags(p)
    add_no_pin(p)
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `merge`."""
    return run_merge(ctx, ctx.args.sources, ctx.args.playlist, dup_mode(ctx.args, default="ask"))


COMMAND = register(
    CommandSpec(
        "merge",
        "Add one or more playlists into target playlists",
        configure,
        run,
        title=lambda args: f"Merge {', '.join(args.sources)} into {', '.join(args.playlist)}",
    )
)

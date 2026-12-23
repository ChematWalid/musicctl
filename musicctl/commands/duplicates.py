"""`musicctl duplicates`: find audio files that hold the same song, and merge them."""

from __future__ import annotations

import argparse

from ..ops.audio_duplicates import merge_changes
from ..query.base import Run
from ..query.duplicates import duplicates, duplicates_options
from .args import add_no_refresh
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `duplicates`."""
    duplicates_options(p)
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `duplicates`: a preview, unless `--merge` was given."""
    bar = ctx.steps()
    state = Run(
        ctx.app,
        dry_run=ctx.dry_run,
        refresh=not ctx.args.no_refresh,
        lock_timeout=ctx.args.lock_timeout,
        progress=bar,
    )
    found = duplicates(None, state, merge=ctx.args.merge)
    state.close()
    bar.finish("Comparison done")
    if ctx.args.merge and ctx.dry_run:
        ctx.out.emit_plan(state.reports[-1], merge_changes(ctx.store, found.groups))
        return state.exit_code
    ctx.out.emit(state.reports[-1], state.messages[-1])
    return state.exit_code


COMMAND = register(
    CommandSpec(
        "duplicates",
        "Find duplicate audio files in the library (--merge keeps the best one)",
        configure,
        run,
        mutates=False,
        title=lambda args: "Merge duplicate files" if args.merge else "",  # the merge takes the lock itself
        kind="task",
    )
)

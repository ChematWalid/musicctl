"""`tarab batch`: download and add every row of a CSV/JSON file."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from ..core.adding import position_for_new
from ..errors import EXIT_PARTIAL, EXIT_USAGE
from ..inputs.batch import load_batch_file
from ..ops.batch import BatchOptions, add_batch
from .args import add_dup_flags, add_no_pin, add_no_refresh, add_position, add_target_playlists, dup_mode
from .base import CommandSpec, Context, register

log = logging.getLogger("tarab")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `batch`."""
    p.add_argument("file", type=Path, help="Path to .csv or .json file")
    add_target_playlists(p, required=False, help_text="Default target playlists")
    add_position(p, "Default position ('start', 'end', or 1-based index)")
    add_dup_flags(p)
    p.add_argument("--yt", action="store_true", help="Force yt-dlp search for text queries")
    add_no_pin(p)
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `batch`. Returns 1 when any row failed or is left."""
    args = ctx.args
    batch_path = args.file.expanduser().resolve()
    if not batch_path.is_file():
        log.error("Batch file not found: %s", batch_path)
        return EXIT_USAGE

    items = load_batch_file(batch_path)
    if not items:
        log.warning("No valid song rows found in %s.", batch_path)
        return 0

    options = BatchOptions(
        playlists=args.playlist,
        position=position_for_new(ctx.cfg, args.at),
        on_duplicate=dup_mode(args, default="skip"),
        force_yt=args.yt,
        pin=not args.no_pin,
        dry_run=ctx.dry_run,
    )
    tracker = ctx.progress(len(items))
    report = add_batch(ctx.store, items, options, tracker.update, ctx.changing)
    done, errors, left = len(report.items), report.errors, len(report.left)
    ctx.out.needs = report.needs
    outcome = f"{done} succeeded, {errors} failed{f', {left} left' if left else ''}"
    tracker.finish(detail=outcome)
    with ctx.changing():
        refreshed = ctx.refresh(report.changed)
    ctx.out.emit(
        {
            "processed": done,
            "errors": errors,
            "items": report.items,
            "failed": report.failed,
            "left": report.left,
            "refreshed": refreshed,
        },
        f"Batch complete: {outcome}.",
    )
    return EXIT_PARTIAL if errors or left else 0


COMMAND = register(
    CommandSpec(
        "batch",
        "Batch download and add songs from a .csv or .json request list",
        configure,
        run,
        locks_itself=True,
        title=lambda args: f"Add the songs listed in {args.file.name}",
        kind="task",
    )
)

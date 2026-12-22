"""`musicctl batch`: download and add every row of a CSV/JSON file."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Any

from ..download import resolve_and_download
from ..errors import EXIT_PARTIAL, EXIT_USAGE
from ..inputs.batch import load_batch_file
from ..ops.edit import add_track
from .args import add_dup_flags, add_no_pin, add_no_refresh, add_position, add_target_playlists, dup_mode
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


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
    """Execute `batch`. Returns 1 when any row failed."""
    args = ctx.args
    batch_path = args.file.expanduser().resolve()
    if not batch_path.is_file():
        log.error("Batch file not found: %s", batch_path)
        return EXIT_USAGE

    items = load_batch_file(batch_path)
    if not items:
        log.warning("No valid track rows found in %s.", batch_path)
        return 0

    policy = dup_mode(args, default="skip")
    changed: list[str] = []
    report: list[dict[str, Any]] = []
    errors = 0
    total = len(items)
    tracker = ctx.progress(total)

    for idx, item in enumerate(items, start=1):
        targets = list(item.playlists) or list(args.playlist)
        if not targets:
            log.error("Row %d skipped: no playlist specified in row or --playlist.", idx)
            errors += 1
            continue
        label_hint = item.query or f"{item.artist} - {item.title}".strip(" -")

        def on_item_progress(item_pct: float, stage: str, _idx: int = idx, _hint: str = label_hint) -> None:
            tracker.update(
                ((_idx - 1 + item_pct / 100.0) / total) * 100.0, detail=f"{_hint}: {stage}", completed=_idx
            )

        try:
            track = resolve_and_download(
                ctx.cfg,
                query=item.query,
                artist=item.artist,
                title=item.title,
                force_yt=args.yt,
                dry_run=ctx.dry_run,
                on_progress=on_item_progress,
            )
        except Exception as exc:  # noqa: BLE001 - one failed row must not abort the batch; logged + counted
            log.error("Row %d failed (%s): %s", idx, label_hint, exc)
            errors += 1
            continue

        row: list[dict[str, Any]] = []
        for pl in targets:
            status, final_pos = add_track(
                ctx.store,
                pl,
                track,
                position=item.position or args.at,
                on_duplicate=policy,
                pin=not args.no_pin,
                dry_run=ctx.dry_run,
            )
            row.append({"playlist": pl, "status": status, "position": final_pos})
            if status in ("added", "moved"):
                changed.append(pl)
        report.append({"row": idx, "track": track.path.name, "results": row})

    tracker.finish(detail=f"{len(report)} succeeded, {errors} failed")
    refreshed = ctx.refresh(changed)
    ctx.out.emit(
        {"processed": len(report), "errors": errors, "items": report, "refreshed": refreshed},
        f"Batch complete: {len(report)} succeeded, {errors} failed.",
    )
    return EXIT_PARTIAL if errors else 0


COMMAND = register(
    CommandSpec(
        "batch",
        "Batch download and add tracks from a .csv or .json request list",
        configure,
        run,
        title=lambda args: f"Add the tracks listed in {args.file.name}",
        kind="task",
    )
)

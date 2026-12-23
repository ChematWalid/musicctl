"""`musicctl recommend`: YouTube Music radio recommendations."""

from __future__ import annotations

import argparse
import logging
from contextlib import nullcontext

from ..core.lock import library_lock
from ..core.manifest import pin_tracks
from ..errors import EXIT_PARTIAL
from ..ops.tracks import localize
from ..ops.transform import insert_entries
from ..query.sources import add_seed_options, recommend
from ..services.recommend import Recommendation, daily_playlist_name, next_available_playlist_name
from ..smart.context import Candidate
from ..ui.plural import count
from .args import add_dup_flags, add_no_pin, add_no_refresh, dup_mode
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `recommend`."""
    add_seed_options(p)
    p.add_argument(
        "--save",
        nargs="?",
        const="Recommendation",
        default="",
        metavar="NAME",
        help="Save as a new playlist (default: Recommendation)",
    )
    p.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite --save playlist name instead of adding (2), (3)...",
    )
    p.add_argument(
        "--daily",
        action="store_true",
        help="Daily mode: overwrite '<Weekday> Recommendation' and auto-download",
    )
    p.add_argument(
        "-p",
        "--playlist",
        nargs="+",
        default=[],
        metavar="DEST",
        help="Add recommendations directly to playlists",
    )
    p.add_argument("--at", default="end", metavar="POS", help="Insert position when using -p/--playlist")
    add_dup_flags(p)
    add_no_pin(p)
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `recommend`: print, save to a new playlist, and/or add to playlists."""
    args = ctx.args
    if args.daily:
        args.from_history = True
    seeds, recs = recommend(ctx.cfg, ctx.store, args)
    if not recs:
        log.warning("No new recommendations found.")
        return EXIT_PARTIAL

    targets = list(args.playlist)
    save_name = ""
    if args.daily:
        save_name = daily_playlist_name()
    elif args.save:
        save_name = next_available_playlist_name(ctx.store, args.save, overwrite=args.overwrite)

    if not save_name and not targets:
        payload = {
            "seeds": [s["text"] for s in seeds],
            "recommendations": [
                {"artist": r.artist, "title": r.title, "url": r.url, "seed": r.seed} for r in recs
            ],
        }
        log.info("Seeds: %s", ", ".join(s["text"] for s in seeds))  # stderr: stdout may feed `musicctl add`
        lines = [f"{i:2d}. {r.label}  ({r.url})" for i, r in enumerate(recs, start=1)]
        ctx.out.emit(payload, "\n".join(lines))
        return 0

    with nullcontext() if ctx.dry_run else library_lock(ctx.cfg.state_dir, timeout=args.lock_timeout):
        return _save(ctx, recs, save_name, targets)


def _save(ctx: Context, recs: list[Recommendation], save_name: str, targets: list[str]) -> int:
    """Download `recs` and add them to `save_name` and/or `targets`."""
    args = ctx.args
    all_targets = ([save_name] if save_name else []) + targets
    tracks = [Candidate("", r.label, r.artist, r.title, 0, 0, url=r.url) for r in recs]
    entries, failed = localize(ctx.store, tracks, ctx.dry_run, ctx.progress(len(recs)))
    downloaded = len(entries)
    replace = bool(save_name) and (args.daily or args.overwrite)
    if replace and entries:  # in one save, so a failed download keeps the old tracks and `undo` finds them
        unique = list({e.filename: e for e in entries}.values())
        ctx.store.save(save_name, unique, dry_run=ctx.dry_run)
        if not args.no_pin and not ctx.dry_run:
            pin_tracks(ctx.cfg.state_dir, save_name, [(e, "end") for e in unique])
    for pl in (targets if replace else all_targets) if entries else []:
        insert_entries(
            ctx.store,
            pl,
            entries,
            position="end" if pl == save_name else args.at,
            dup_mode=dup_mode(args, default="skip"),
            pin=not args.no_pin,
            dry_run=ctx.dry_run,
        )

    refreshed = ctx.refresh(all_targets)
    ctx.out.emit(
        {"playlists": all_targets, "downloaded": downloaded, "failed": failed, "refreshed": refreshed},
        f"Recommendations saved to {', '.join(all_targets)} ({count(downloaded, 'song')}, {failed} failed).",
    )
    return EXIT_PARTIAL if failed and not downloaded else 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" when it only prints)."""
    if args.daily:
        return "Make the daily recommendations"
    if args.save:
        return f"Save recommendations as {args.save}"
    return f"Add recommendations to {', '.join(args.playlist)}" if args.playlist else ""


COMMAND = register(
    CommandSpec(
        "recommend",
        "Recommend songs from your vibe/history/playlists (print, save new playlist, or add)",
        configure,
        run,
        aliases=("rec",),
        mutates=False,
        title=title,  # takes the lock itself, only while saving
        kind="task",
    )
)

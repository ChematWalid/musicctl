"""`musicctl recommend`: YouTube Music radio recommendations."""

from __future__ import annotations

import argparse
import logging

from ..download import resolve_and_download
from ..errors import EXIT_PARTIAL
from ..ops.edit import add_track
from ..services.recommend import (
    daily_playlist_name,
    fetch_recommendations,
    next_available_playlist_name,
    pick_seeds,
)
from .args import add_dup_flags, add_no_pin, add_no_refresh, dup_mode, history_source
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `recommend`."""
    p.add_argument("-s", "--size", type=int, default=15, help="Number of recommendations (default: 15)")
    p.add_argument(
        "--from", dest="from_playlists", nargs="+", default=[], metavar="PL", help="Seed from playlist(s)"
    )
    p.add_argument(
        "--from-history", action="store_true", help="Seed from most-played songs in cliamp history"
    )
    p.add_argument(
        "--seed", nargs="+", default=[], metavar="SONG", help="Explicit seed track(s) ('Artist - Title')"
    )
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
        help="Add recommendations directly to playlist(s)",
    )
    p.add_argument("--at", default="end", metavar="POS", help="Insert position when using -p/--playlist")
    add_dup_flags(p)
    p.add_argument("--include-known", action="store_true", help="Include songs already in Tracks/")
    add_no_pin(p)
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `recommend`: print, save to a new playlist, and/or add to playlists."""
    args = ctx.args
    seeds = pick_seeds(
        ctx.store,
        from_playlists=args.from_playlists,
        explicit_seeds=args.seed,
        from_history=args.from_history or args.daily,
        history_source=history_source(ctx),
    )
    recs = fetch_recommendations(ctx.cfg, seeds, size=args.size, include_known=args.include_known)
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
            "seeds": seeds,
            "recommendations": [
                {"artist": r.artist, "title": r.title, "url": r.url, "seed": r.seed} for r in recs
            ],
        }
        lines = [f"Seeds: {', '.join(seeds)}", ""] + [
            f"{i:2d}. {r.label}  ({r.url})" for i, r in enumerate(recs, start=1)
        ]
        ctx.out.emit(payload, "\n".join(lines))
        return 0

    if save_name and (args.daily or args.overwrite) and not ctx.dry_run:
        ctx.store.save(save_name, [])

    policy = dup_mode(args, default="skip")
    tracker = ctx.progress(len(recs))
    downloaded = failed = 0
    all_targets = ([save_name] if save_name else []) + targets

    for idx, rec in enumerate(recs, start=1):

        def on_progress(item_pct: float, stage: str, _idx: int = idx, _lbl: str = rec.label) -> None:
            tracker.update(
                ((_idx - 1 + item_pct / 100.0) / len(recs)) * 100.0, detail=f"{_lbl}: {stage}", completed=_idx
            )

        try:
            track = resolve_and_download(
                ctx.cfg,
                query=rec.label,
                artist=rec.artist.split(",")[0].strip(),
                title=rec.title,
                dry_run=ctx.dry_run,
                on_progress=on_progress,
            )
            downloaded += 1
        except Exception as exc:  # noqa: BLE001 - one failed download must not abort the rest; logged + counted
            log.warning("Failed to download '%s': %s", rec.label, exc)
            failed += 1
            continue

        for pl in all_targets:
            add_track(
                ctx.store,
                pl,
                track,
                position="end" if pl == save_name else args.at,
                on_duplicate=policy,
                pin=not args.no_pin,
                dry_run=ctx.dry_run,
            )

    tracker.finish(detail=f"{downloaded} ready, {failed} failed")
    refreshed = ctx.refresh(all_targets)
    ctx.out.emit(
        {"playlists": all_targets, "downloaded": downloaded, "failed": failed, "refreshed": refreshed},
        f"Recommendations saved to {', '.join(all_targets)} ({downloaded} tracks, {failed} failed).",
    )
    return 0


COMMAND = register(
    CommandSpec(
        "recommend",
        "Recommend songs from your vibe/history/playlists (print, save new playlist, or add)",
        configure,
        run,
        aliases=("rec",),
    )
)

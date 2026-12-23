"""`musicctl add`: download or reuse a track and insert it into playlists."""

from __future__ import annotations

import argparse
from typing import Any

from ..core.models import TrackResult
from ..download import resolve_and_download
from ..errors import EXIT_PARTIAL
from ..ops.duplicates import DuplicatePolicy
from ..ops.edit import add_track
from ..ops.tracks import localize
from ..ops.transform import insert_entries
from ..query.text import read_tracks
from ..ui.prompt import ask_duplicate_policy
from .args import add_dup_flags, add_no_pin, add_no_refresh, add_position, add_target_playlists, dup_mode
from .base import CommandSpec, Context, register
from .merge import run_merge


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `add`."""
    p.add_argument(
        "query",
        nargs="?",
        default="",
        help="YouTube URL, Spotify URL, local file, or 'Artist - Title' (omit to read tracks from stdin)",
    )
    p.add_argument("-a", "--artist", default="", help="Artist name")
    p.add_argument("-t", "--title", default="", help="Song title")
    p.add_argument(
        "--from-playlist",
        nargs="+",
        default=[],
        metavar="SRC",
        help="Add all tracks from existing playlists",
    )
    add_target_playlists(p, required=True, help_text="Target playlists")
    add_position(p, "Position: 'start', 'end' (default), or 1-based index")
    add_dup_flags(p)
    p.add_argument("--yt", action="store_true", help="Force yt-dlp search instead of spotDL")
    p.add_argument("--no-fallback-yt", action="store_true", help="Do not fall back to yt-dlp if spotDL fails")
    add_no_pin(p)
    add_no_refresh(p)


def add_piped(ctx: Context) -> int:
    """`PRODUCER | musicctl add -p NAME`: add every track read from stdin, in order."""
    args = ctx.args
    tracks = read_tracks(ctx.store)
    entries, failed = localize(ctx.store, tracks, ctx.dry_run, ctx.progress(len(tracks)))
    results = {
        name: insert_entries(
            ctx.store,
            name,
            entries,
            position=args.at,
            dup_mode=dup_mode(args, default="skip"),
            pin=not args.no_pin,
            dry_run=ctx.dry_run,
        )
        for name in args.playlist
    }
    refreshed = ctx.refresh(args.playlist)
    ctx.out.emit(
        {"results": results, "failed": failed, "refreshed": refreshed},
        "\n".join(f"{n}: added {r['added']}, skipped {r['skipped']}" for n, r in results.items()),
    )
    return EXIT_PARTIAL if failed else 0


def _add_to_targets(
    ctx: Context, track: TrackResult, policy: DuplicatePolicy
) -> tuple[list[dict[str, Any]], list[str]]:
    """What happened in each target playlist, and the names of those that changed."""
    results: list[dict[str, Any]] = []
    changed: list[str] = []
    for raw_name in ctx.args.playlist:
        name = ctx.store.resolve(raw_name)
        is_dup = any(e.filename == track.path.name for e in ctx.store.load(name))
        effective = ask_duplicate_policy(policy, 1 if is_dup else 0, name)
        status, pos = add_track(
            ctx.store,
            raw_name,
            track,
            position=ctx.args.at,
            on_duplicate=effective,
            pin=not ctx.args.no_pin,
            dry_run=ctx.dry_run,
        )
        results.append({"playlist": name, "status": status, "position": pos})
        if status in ("added", "moved"):
            changed.append(raw_name)
    return results, changed


def run(ctx: Context) -> int:
    """Execute `add`."""
    args = ctx.args
    policy = dup_mode(args, default="ask")
    if not (args.query or args.artist or args.title or args.from_playlist):
        return add_piped(ctx)
    if args.from_playlist:
        return run_merge(ctx, args.from_playlist, args.playlist, policy)

    tracker = ctx.progress()
    track = resolve_and_download(
        ctx.cfg,
        query=args.query,
        artist=args.artist,
        title=args.title,
        force_yt=args.yt,
        fallback_yt=not args.no_fallback_yt,
        dry_run=ctx.dry_run,
        on_progress=tracker.update,
    )
    tracker.finish(detail=track.path.name)

    results, changed = _add_to_targets(ctx, track, policy)
    refreshed = ctx.refresh(changed)
    lines = [f"Track: {track.path.name} ({'reused' if track.reused else 'downloaded'})"]
    lines += [f"  - {r['playlist']}: {r['status']} at #{r['position']}" for r in results]
    if changed and not args.no_refresh and not ctx.dry_run:
        lines.append(
            "Refreshed: " + ", ".join(f"{k}={'ok' if v else 'skipped'}" for k, v in refreshed.items())
        )
    ctx.out.emit(
        {"track": str(track.path), "reused": track.reused, "results": results, "refreshed": refreshed},
        "\n".join(lines),
    )
    return 0


COMMAND = register(
    CommandSpec(
        "add",
        "Download/reuse a track (or --from-playlist) and add it to playlists",
        configure,
        run,
        title=lambda args: (
            f"Add {args.query or ' - '.join(filter(None, (args.artist, args.title))) or ', '.join(args.from_playlist) or 'tracks'} to {', '.join(args.playlist)}"
        ),
        kind="task",
    )
)

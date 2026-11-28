"""Command-line interface for musicctl."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import __version__
from .batch import BatchItem, load_batch_file
from .config import DEFAULT_CONFIG_PATH, MusicConfig, load_config
from .downloader import resolve_and_download
from .lock import LibraryBusyError, library_lock
from .manifest import ManifestError, load_manifest, unpin_track
from .playlist_ops import (
    add_track_to_playlist,
    dedupe_playlist,
    diff_playlists,
    merge_playlists,
    parse_m3u8,
    refresh_players,
    remove_track_from_playlist,
    resolve_duplicate_policy,
    resolve_playlist_name,
    shuffle_playlist,
    slice_playlist,
    sync_playlist_artifacts,
)
from .progress import ProgressTracker
from .recommend import (
    daily_playlist_name,
    fetch_recommendations,
    next_available_playlist_name,
    pick_seeds,
)
from .stats import gather_library_stats

log = logging.getLogger("musicctl")

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_USAGE = 2
EXIT_BUSY = 3


def configure_logging(verbose: bool, quiet: bool) -> None:
    level = logging.DEBUG if verbose else (logging.ERROR if quiet else logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(levelname)s: %(message)s",
        stream=sys.stderr,
    )


def _add_dup_flags(parser: argparse.ArgumentParser) -> None:
    dup = parser.add_mutually_exclusive_group()
    dup.add_argument("--no-dupes", action="store_true", help="Skip tracks already in target playlist")
    dup.add_argument("--force", action="store_true", help="Add without checking for duplicates")
    dup.add_argument("--move", action="store_true", help="Move existing entry to --at position")


def _add_global_options(parser: argparse.ArgumentParser, suppress_defaults: bool) -> None:
    """
    Register options accepted both before and after the subcommand.

    The subcommand copies use `argparse.SUPPRESS` defaults so they only set a value when
    the flag is actually given; otherwise they would overwrite what was parsed before
    the subcommand (e.g. `musicctl -c other.toml add ...` silently using the default config).
    """

    def default(value: object) -> object:
        return argparse.SUPPRESS if suppress_defaults else value

    parser.add_argument(
        "-c", "--config", type=Path, default=default(DEFAULT_CONFIG_PATH), help="Path to config.toml"
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        default=default(False),
        help="Preview changes without modifying files",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", default=default(False), help="Enable debug logging"
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", default=default(False), help="Suppress non-error output"
    )
    parser.add_argument(
        "--lock-timeout",
        type=float,
        default=default(10.0),
        metavar="SECONDS",
        help="Wait this long for a running sync to release the library lock (default: 10)",
    )
    parser.add_argument(
        "--json",
        dest="json_out",
        action="store_true",
        default=default(False),
        help="Emit machine-readable JSON output",
    )


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    _add_global_options(common, suppress_defaults=True)

    parser = argparse.ArgumentParser(
        prog="musicctl",
        description="Modular CLI to add, recommend, merge, slice, dedupe, and inspect local playlists.",
        epilog=(
            "Examples:\n"
            "  musicctl add 'Chase Atlantic - Friends' -p Liked YA --at start\n"
            "  musicctl add --from-playlist Ezikiel -p Liked --at 10 --no-dupes\n"
            "  musicctl recommend --from Liked --size 15 --save\n"
            "  musicctl recommend --from-history -p YA --at end\n"
            "  musicctl merge Ezikiel YA -p Combined --at end --no-dupes\n"
            "  musicctl dedupe Liked\n"
            "  musicctl slice Liked Chill --artist 'Chase Atlantic' --random 25\n"
            "  musicctl stats\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_global_options(parser, suppress_defaults=False)
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    # add
    p_add = sub.add_parser(
        "add",
        parents=[common],
        help="Download/reuse a track (or --from-playlist) and add it to playlist(s)",
    )
    p_add.add_argument(
        "query", nargs="?", default="", help="YouTube URL, Spotify URL, local file, or 'Artist - Title'"
    )
    p_add.add_argument("-a", "--artist", default="", help="Artist name")
    p_add.add_argument("-t", "--title", default="", help="Song title")
    p_add.add_argument(
        "--from-playlist",
        nargs="+",
        default=[],
        metavar="SRC",
        help="Add all tracks from existing playlist(s)",
    )
    p_add.add_argument(
        "-p", "--playlist", "--into", nargs="+", required=True, metavar="NAME", help="Target playlist(s)"
    )
    p_add.add_argument(
        "--at", default="end", metavar="POS", help="Position: 'start', 'end' (default), or 1-based index"
    )
    _add_dup_flags(p_add)
    p_add.add_argument("--yt", action="store_true", help="Force yt-dlp search instead of spotDL")
    p_add.add_argument(
        "--no-fallback-yt", action="store_true", help="Do not fall back to yt-dlp if spotDL fails"
    )
    p_add.add_argument("--no-pin", action="store_true", help="Do not pin in local_additions.json")
    p_add.add_argument("--no-refresh", action="store_true", help="Skip refreshing cliamp and rmpc")

    # batch
    p_batch = sub.add_parser(
        "batch",
        aliases=["import"],
        parents=[common],
        help="Batch download and add tracks from a .csv or .json file",
    )
    p_batch.add_argument("file", type=Path, help="Path to .csv or .json file")
    p_batch.add_argument(
        "-p", "--playlist", "--into", nargs="+", default=[], metavar="NAME", help="Default target playlist(s)"
    )
    p_batch.add_argument(
        "--at", default="end", metavar="POS", help="Default position ('start', 'end', or 1-based index)"
    )
    _add_dup_flags(p_batch)
    p_batch.add_argument("--yt", action="store_true", help="Force yt-dlp search for text queries")
    p_batch.add_argument("--no-pin", action="store_true", help="Do not pin in local_additions.json")
    p_batch.add_argument("--no-refresh", action="store_true", help="Skip refreshing cliamp and rmpc")

    # recommend
    p_rec = sub.add_parser(
        "recommend",
        aliases=["rec"],
        parents=[common],
        help="Recommend songs from your vibe/history/playlists (print, save new playlist, or add)",
    )
    p_rec.add_argument("-s", "--size", type=int, default=15, help="Number of recommendations (default: 15)")
    p_rec.add_argument(
        "--from", dest="from_playlists", nargs="+", default=[], metavar="PL", help="Seed from playlist(s)"
    )
    p_rec.add_argument(
        "--from-history", action="store_true", help="Seed from most-played songs in cliamp history"
    )
    p_rec.add_argument(
        "--seed", nargs="+", default=[], metavar="SONG", help="Explicit seed track(s) ('Artist - Title')"
    )
    p_rec.add_argument(
        "--save",
        nargs="?",
        const="Recommendation",
        default="",
        metavar="NAME",
        help="Save as a new playlist (default: Recommendation)",
    )
    p_rec.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite --save playlist name instead of adding (2), (3)...",
    )
    p_rec.add_argument(
        "--daily",
        action="store_true",
        help="Daily mode: overwrite '<Weekday> Recommendation' and auto-download",
    )
    p_rec.add_argument(
        "-p",
        "--playlist",
        nargs="+",
        default=[],
        metavar="DEST",
        help="Add recommendations directly to playlist(s)",
    )
    p_rec.add_argument("--at", default="end", metavar="POS", help="Insert position when using -p/--playlist")
    _add_dup_flags(p_rec)
    p_rec.add_argument("--include-known", action="store_true", help="Include songs already in Tracks/")
    p_rec.add_argument("--no-pin", action="store_true", help="Do not pin in local_additions.json")
    p_rec.add_argument("--no-refresh", action="store_true", help="Skip refreshing cliamp and rmpc")

    # merge
    p_merge = sub.add_parser(
        "merge", parents=[common], help="Add one or more playlists into target playlist(s)"
    )
    p_merge.add_argument("sources", nargs="+", metavar="SRC", help="Source playlist(s)")
    p_merge.add_argument(
        "-p", "--playlist", "--into", nargs="+", required=True, metavar="DEST", help="Target playlist(s)"
    )
    p_merge.add_argument(
        "--at", default="end", metavar="POS", help="Position: 'start', 'end', or 1-based index"
    )
    _add_dup_flags(p_merge)
    p_merge.add_argument("--no-pin", action="store_true", help="Do not pin in local_additions.json")
    p_merge.add_argument("--no-refresh", action="store_true", help="Skip refreshing cliamp and rmpc")

    # dedupe
    p_dedupe = sub.add_parser("dedupe", parents=[common], help="Remove duplicate tracks from playlist(s)")
    p_dedupe.add_argument("playlists", nargs="+", metavar="NAME", help="Playlist(s) to deduplicate")
    p_dedupe.add_argument(
        "--keep",
        choices=["first", "last"],
        default="first",
        help="Keep first or last occurrence (default: first)",
    )
    p_dedupe.add_argument("--no-refresh", action="store_true", help="Skip refreshing cliamp and rmpc")

    # slice
    p_slice = sub.add_parser(
        "slice",
        aliases=["subplaylist"],
        parents=[common],
        help="Create a sub-playlist from another playlist",
    )
    p_slice.add_argument("source", help="Source playlist name")
    p_slice.add_argument("dest", nargs="?", default="", help="New sub-playlist name (or use --into)")
    p_slice.add_argument(
        "-o", "--out", "--into", dest="dest_flag", default="", metavar="NAME", help="New sub-playlist name"
    )
    p_slice.add_argument(
        "--range", dest="range_spec", default="", metavar="A:B", help="1-based slice range (e.g. 1:50)"
    )
    p_slice.add_argument(
        "--random", dest="random_n", type=int, default=0, metavar="N", help="Pick N random tracks"
    )
    p_slice.add_argument("--artist", default="", help="Filter by artist substring")
    p_slice.add_argument("--match", default="", help="Filter by title/filename substring")
    p_slice.add_argument(
        "--exclude", nargs="+", default=[], metavar="PL", help="Exclude tracks present in these playlist(s)"
    )
    p_slice.add_argument(
        "--sort", choices=["artist", "title", "duration"], default="", help="Sort resulting tracks"
    )
    p_slice.add_argument("--reverse", action="store_true", help="Reverse track order")
    p_slice.add_argument("--no-pin", action="store_true", help="Do not pin in local_additions.json")
    p_slice.add_argument("--no-refresh", action="store_true", help="Skip refreshing cliamp and rmpc")

    # shuffle
    p_shuf = sub.add_parser(
        "shuffle", parents=[common], help="Shuffle a playlist in-place or into a new playlist"
    )
    p_shuf.add_argument("playlist", help="Source playlist name")
    p_shuf.add_argument(
        "-o",
        "--out",
        "--into",
        default="",
        metavar="DEST",
        help="Optional destination playlist name (created if missing; default: in-place)",
    )
    p_shuf.add_argument("--no-refresh", action="store_true", help="Skip refreshing cliamp and rmpc")

    # diff
    p_diff = sub.add_parser(
        "diff", parents=[common], help="Compare shared and unique tracks between two playlists"
    )
    p_diff.add_argument("first", help="First playlist")
    p_diff.add_argument("second", help="Second playlist")

    # stats
    p_stats = sub.add_parser(
        "stats", parents=[common], help="Show library and cliamp listening history stats"
    )
    p_stats.add_argument(
        "--top", type=int, default=10, help="Number of top tracks/artists to show (default: 10)"
    )

    # remove
    p_rm = sub.add_parser(
        "remove", aliases=["rm"], parents=[common], help="Remove a track from one or more playlists"
    )
    p_rm.add_argument("first", help="Track index/substring (with -p), or playlist name (positional)")
    p_rm.add_argument(
        "second", nargs="?", default="", help="Track index/substring when playlist is passed positionally"
    )
    p_rm.add_argument("-p", "--playlist", nargs="+", default=[], metavar="NAME", help="Target playlist(s)")
    p_rm.add_argument("--no-refresh", action="store_true", help="Skip refreshing cliamp and rmpc")

    # list
    p_ls = sub.add_parser(
        "list", aliases=["ls"], parents=[common], help="List playlists or tracks inside a playlist"
    )
    p_ls.add_argument("playlist", nargs="?", default="", help="Optional playlist name to inspect")

    # refresh
    p_ref = sub.add_parser(
        "refresh", parents=[common], help="Refresh cliamp and rmpc from current .m3u8 files"
    )
    p_ref.add_argument(
        "-p", "--playlist", nargs="*", default=[], metavar="NAME", help="Playlists to refresh (default: all)"
    )

    # unpin
    p_unpin = sub.add_parser(
        "unpin", parents=[common], help="Unpin a locally-added track from local_additions.json"
    )
    p_unpin.add_argument("playlist", help="Playlist name")
    p_unpin.add_argument("filename", help="Exact filename in Tracks/ (e.g. 'Artist - Title.mp3')")

    return parser


def _dup_mode(args: argparse.Namespace, default: str = "ask") -> str:
    if getattr(args, "no_dupes", False):
        return "skip"
    if getattr(args, "force", False):
        return "allow"
    if getattr(args, "move", False):
        return "move"
    return default


def _emit(args: argparse.Namespace, payload: dict[str, Any], message: str) -> None:
    if args.json_out:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif not args.quiet:
        print(message)


def cmd_add(cfg: MusicConfig, args: argparse.Namespace) -> int:
    dup_mode = _dup_mode(args, default="ask")
    if args.from_playlist:
        return _run_merge(
            cfg,
            args.from_playlist,
            args.playlist,
            args.at,
            dup_mode,
            not args.no_pin,
            not args.no_refresh,
            args,
        )

    tracker = ProgressTracker(total=1, enabled=not args.quiet and not args.json_out and not args.dry_run)
    track = resolve_and_download(
        cfg,
        query=args.query,
        artist=args.artist,
        title=args.title,
        force_yt=args.yt,
        fallback_yt=not args.no_fallback_yt,
        dry_run=args.dry_run,
        on_progress=tracker.update,
    )
    tracker.finish(detail=track.path.name)

    results: list[dict[str, Any]] = []
    changed_playlists: list[str] = []

    for pl in args.playlist:
        safe_pl = resolve_playlist_name(cfg.playlists_dir, pl)
        existing = parse_m3u8(cfg.playlists_dir / f"{safe_pl}.m3u8")
        is_dup = any(e.filename == track.path.name for e in existing)
        eff_mode = resolve_duplicate_policy(dup_mode, 1 if is_dup else 0, safe_pl)
        status, pos = add_track_to_playlist(
            cfg,
            pl,
            track,
            position=args.at,
            on_duplicate=eff_mode,
            pin=not args.no_pin,
            dry_run=args.dry_run,
        )
        results.append({"playlist": safe_pl, "status": status, "position": pos})
        if status in ("added", "moved"):
            changed_playlists.append(pl)

    refreshed = {"cliamp": False, "rmpc": False}
    if changed_playlists and not args.no_refresh:
        refreshed = refresh_players(cfg, changed_playlists, dry_run=args.dry_run)

    summary_lines = [f"Track: {track.path.name} ({'reused' if track.reused else 'downloaded'})"]
    for r in results:
        summary_lines.append(f"  - {r['playlist']}: {r['status']} at #{r['position']}")
    if changed_playlists and not args.no_refresh and not args.dry_run:
        summary_lines.append(
            f"Refreshed: cliamp={'ok' if refreshed['cliamp'] else 'skipped'}, rmpc={'ok' if refreshed['rmpc'] else 'skipped'}"
        )

    _emit(
        args,
        {"track": str(track.path), "reused": track.reused, "results": results, "refreshed": refreshed},
        "\n".join(summary_lines),
    )
    return 0


def cmd_batch(cfg: MusicConfig, args: argparse.Namespace) -> int:
    batch_path = args.file.expanduser().resolve()
    if not batch_path.is_file():
        log.error("Batch file not found: %s", batch_path)
        return 2

    items: list[BatchItem] = load_batch_file(batch_path)
    if not items:
        log.warning("No valid track rows found in %s.", batch_path)
        return 0

    dup_mode = _dup_mode(args, default="skip")
    changed_playlists: list[str] = []
    report: list[dict[str, Any]] = []
    errors = 0
    total = len(items)
    tracker = ProgressTracker(total=total, enabled=not args.quiet and not args.json_out and not args.dry_run)

    for idx, item in enumerate(items, start=1):
        targets = list(item.playlists) or list(args.playlist)
        if not targets:
            log.error("Row %d skipped: no playlist specified in row or --playlist.", idx)
            errors += 1
            continue

        pos = item.position or args.at
        label_hint = item.query or f"{item.artist} - {item.title}".strip(" -")

        def on_item_progress(item_pct: float, stage: str, _idx: int = idx, _hint: str = label_hint) -> None:
            overall = ((_idx - 1 + item_pct / 100.0) / total) * 100.0
            tracker.update(overall, detail=f"{_hint}: {stage}", completed=_idx)

        try:
            track = resolve_and_download(
                cfg,
                query=item.query,
                artist=item.artist,
                title=item.title,
                force_yt=args.yt,
                dry_run=args.dry_run,
                on_progress=on_item_progress,
            )
        except Exception as exc:  # noqa: BLE001 - one failed row must not abort the batch; logged + counted
            log.error("Row %d failed (%s): %s", idx, label_hint, exc)
            errors += 1
            continue

        row_res = []
        for pl in targets:
            status, final_pos = add_track_to_playlist(
                cfg,
                pl,
                track,
                position=pos,
                on_duplicate=dup_mode,
                pin=not args.no_pin,
                dry_run=args.dry_run,
            )
            row_res.append({"playlist": pl, "status": status, "position": final_pos})
            if status in ("added", "moved"):
                changed_playlists.append(pl)
        report.append({"row": idx, "track": track.path.name, "results": row_res})

    tracker.finish(detail=f"{len(report)} succeeded, {errors} failed")
    refreshed = {"cliamp": False, "rmpc": False}
    if changed_playlists and not args.no_refresh:
        refreshed = refresh_players(cfg, changed_playlists, dry_run=args.dry_run)

    if args.json_out:
        print(
            json.dumps(
                {"processed": len(report), "errors": errors, "items": report, "refreshed": refreshed},
                indent=2,
                ensure_ascii=False,
            )
        )
    elif not args.quiet:
        print(f"Batch complete: {len(report)} succeeded, {errors} failed.")
    return 1 if errors else 0


def cmd_recommend(cfg: MusicConfig, args: argparse.Namespace) -> int:
    seeds = pick_seeds(
        cfg,
        from_playlists=args.from_playlists,
        explicit_seeds=args.seed,
        from_history=args.from_history or args.daily,
    )
    recs = fetch_recommendations(cfg, seeds, size=args.size, include_known=args.include_known)
    if not recs:
        log.warning("No new recommendations found.")
        return 1

    target_playlists = list(args.playlist)
    save_name = ""
    if args.daily:
        save_name = daily_playlist_name()
    elif args.save:
        save_name = next_available_playlist_name(cfg.playlists_dir, args.save, overwrite=args.overwrite)

    # Text-only mode
    if not save_name and not target_playlists:
        payload = {
            "seeds": seeds,
            "recommendations": [
                {"artist": r.artist, "title": r.title, "url": r.url, "seed": r.seed} for r in recs
            ],
        }
        lines = [f"Seeds: {', '.join(seeds)}", ""]
        for i, r in enumerate(recs, start=1):
            lines.append(f"{i:2d}. {r.label}  ({r.url})")
        _emit(args, payload, "\n".join(lines))
        return 0

    # Download & add to save_name and/or target_playlists
    if save_name and (args.daily or args.overwrite) and not args.dry_run:
        sync_playlist_artifacts(cfg, save_name, [], dry_run=False)

    dup_mode = _dup_mode(args, default="skip")
    tracker = ProgressTracker(
        total=len(recs), enabled=not args.quiet and not args.json_out and not args.dry_run
    )
    downloaded = 0
    failed = 0
    all_targets = ([save_name] if save_name else []) + target_playlists

    for idx, rec in enumerate(recs, start=1):

        def on_rec_prog(item_pct: float, stage: str, _idx: int = idx, _lbl: str = rec.label) -> None:
            overall = ((_idx - 1 + item_pct / 100.0) / len(recs)) * 100.0
            tracker.update(overall, detail=f"{_lbl}: {stage}", completed=_idx)

        try:
            track = resolve_and_download(
                cfg,
                query=rec.label,
                artist=rec.artist.split(",")[0].strip(),
                title=rec.title,
                dry_run=args.dry_run,
                on_progress=on_rec_prog,
            )
            downloaded += 1
        except Exception as exc:  # noqa: BLE001 - one failed download must not abort the rest; logged + counted
            log.warning("Failed to download '%s': %s", rec.label, exc)
            failed += 1
            continue

        for pl in all_targets:
            pos = "end" if pl == save_name else args.at
            add_track_to_playlist(
                cfg,
                pl,
                track,
                position=pos,
                on_duplicate=dup_mode,
                pin=not args.no_pin,
                dry_run=args.dry_run,
            )

    tracker.finish(detail=f"{downloaded} ready, {failed} failed")
    refreshed = {"cliamp": False, "rmpc": False}
    if all_targets and not args.no_refresh:
        refreshed = refresh_players(cfg, all_targets, dry_run=args.dry_run)

    _emit(
        args,
        {"playlists": all_targets, "downloaded": downloaded, "failed": failed, "refreshed": refreshed},
        f"Recommendations saved to {', '.join(all_targets)} ({downloaded} tracks, {failed} failed).",
    )
    return 0


def _run_merge(
    cfg: MusicConfig,
    sources: list[str],
    destinations: list[str],
    position: str,
    dup_mode: str,
    pin: bool,
    do_refresh: bool,
    args: argparse.Namespace,
) -> int:
    results = {}
    for dest in destinations:
        results[dest] = merge_playlists(
            cfg, sources, dest, position=position, dup_mode=dup_mode, pin=pin, dry_run=args.dry_run
        )
    if do_refresh:
        refresh_players(cfg, destinations, dry_run=args.dry_run)
    lines = [
        f"{dest}: added {r['added']}, skipped {r['skipped']} (total {r['total']})"
        for dest, r in results.items()
    ]
    _emit(args, {"sources": sources, "results": results}, "\n".join(lines))
    return 0


def cmd_merge(cfg: MusicConfig, args: argparse.Namespace) -> int:
    return _run_merge(
        cfg,
        args.sources,
        args.playlist,
        args.at,
        _dup_mode(args, default="ask"),
        not args.no_pin,
        not args.no_refresh,
        args,
    )


def cmd_dedupe(cfg: MusicConfig, args: argparse.Namespace) -> int:
    results = {}
    changed = []
    for pl in args.playlists:
        res = dedupe_playlist(cfg, pl, keep=args.keep, dry_run=args.dry_run)
        results[pl] = res
        if res["removed"] > 0:
            changed.append(pl)
    if changed and not args.no_refresh:
        refresh_players(cfg, changed, dry_run=args.dry_run)
    lines = [
        f"{pl}: removed {r['removed']} duplicate(s) ({r['before']} -> {r['after']})"
        for pl, r in results.items()
    ]
    _emit(args, results, "\n".join(lines))
    return 0


def cmd_slice(cfg: MusicConfig, args: argparse.Namespace) -> int:
    dest = args.dest_flag or args.dest
    if not dest:
        log.error("Specify destination playlist name positionally or with --into.")
        return 2
    res = slice_playlist(
        cfg,
        args.source,
        dest,
        range_spec=args.range_spec,
        random_n=args.random_n,
        artist_filter=args.artist,
        match_filter=args.match,
        exclude_playlists=args.exclude,
        sort_by=args.sort,
        reverse=args.reverse,
        pin=not args.no_pin,
        dry_run=args.dry_run,
    )
    if not args.no_refresh:
        refresh_players(cfg, [dest], dry_run=args.dry_run)
    _emit(
        args,
        {"source": args.source, "dest": dest, **res},
        f"Created sub-playlist '{dest}' with {res['tracks']} track(s).",
    )
    return 0


def cmd_shuffle(cfg: MusicConfig, args: argparse.Namespace) -> int:
    target = args.out or args.playlist
    res = shuffle_playlist(cfg, args.playlist, dest_name=args.out, dry_run=args.dry_run)
    if not args.no_refresh:
        refresh_players(cfg, [target], dry_run=args.dry_run)
    _emit(args, {"playlist": target, **res}, f"Shuffled '{target}' ({res['tracks']} tracks).")
    return 0


def cmd_diff(cfg: MusicConfig, args: argparse.Namespace) -> int:
    res = diff_playlists(cfg, args.first, args.second)
    lines = [
        f"Shared: {len(res['shared'])}",
        f"Only in {args.first}: {len(res['only_first'])}",
        f"Only in {args.second}: {len(res['only_second'])}",
    ]
    _emit(args, res, "\n".join(lines))
    return 0


def cmd_stats(cfg: MusicConfig, args: argparse.Namespace) -> int:
    st = gather_library_stats(cfg, top_n=args.top)
    lines = [
        f"Tracks dir:    {st['tracks_dir']} ({st['unique_tracks']} files, {st['total_mib']} MiB)",
        f"Playlists:     {len(st['playlists'])}",
    ]
    for p in st["playlists"]:
        lines.append(f"  - {p['name']}: {p['tracks']} tracks")
    lines.append(f"Cliamp plays:  {st['total_plays']} recorded")
    if st["top_artists"]:
        lines.append("Top artists:")
        for a in st["top_artists"]:
            lines.append(f"  {a['plays']:3d}x  {a['artist']}")
    if st["top_tracks"]:
        lines.append("Top tracks:")
        for t in st["top_tracks"]:
            lines.append(f"  {t['plays']:3d}x  {t['track']}")
    _emit(args, st, "\n".join(lines))
    return 0


def cmd_remove(cfg: MusicConfig, args: argparse.Namespace) -> int:
    if args.playlist:
        playlists = list(args.playlist)
        target = args.first
    elif args.second:
        playlists = [args.first]
        target = args.second
    else:
        log.error(
            "Specify target playlist(s) with -p/--playlist, or use: musicctl remove <playlist> <target>"
        )
        return 2

    all_removed: dict[str, list[str]] = {}
    changed: list[str] = []
    for pl in playlists:
        removed = remove_track_from_playlist(cfg, pl, target, dry_run=args.dry_run)
        if removed:
            all_removed[pl] = removed
            changed.append(pl)
        else:
            log.warning("No matching tracks found for '%s' in '%s'.", target, pl)

    if not changed:
        return 1
    if not args.no_refresh:
        refresh_players(cfg, changed, dry_run=args.dry_run)

    lines = [f"Removed from {pl}: {', '.join(names)}" for pl, names in all_removed.items()]
    _emit(args, {"target": target, "removed": all_removed}, "\n".join(lines))
    return 0


def cmd_list(cfg: MusicConfig, args: argparse.Namespace) -> int:
    manifest = load_manifest(cfg.state_dir)
    if not args.playlist:
        pls = sorted(cfg.playlists_dir.glob("*.m3u8")) if cfg.playlists_dir.is_dir() else []
        rows = []
        for p in pls:
            entries = parse_m3u8(p)
            pinned = len(manifest.get(p.stem, []))
            rows.append({"name": p.stem, "tracks": len(entries), "pinned": pinned})
        if args.json_out:
            print(json.dumps(rows, indent=2, ensure_ascii=False))
        else:
            for r in rows:
                pin_note = f" ({r['pinned']} pinned)" if r["pinned"] else ""
                print(f"{r['name']}: {r['tracks']} tracks{pin_note}")
        return 0

    safe = resolve_playlist_name(cfg.playlists_dir, args.playlist)
    m3u8 = cfg.playlists_dir / f"{safe}.m3u8"
    if not m3u8.is_file():
        log.error("Playlist not found: %s", m3u8)
        return 2
    entries = parse_m3u8(m3u8)
    pinned_files = {e.get("file") for e in manifest.get(safe, [])}
    if args.json_out:
        print(
            json.dumps(
                [
                    {
                        "index": i,
                        "label": e.label,
                        "file": e.filename,
                        "duration": e.duration,
                        "pinned": e.filename in pinned_files,
                    }
                    for i, e in enumerate(entries, start=1)
                ],
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        for i, e in enumerate(entries, start=1):
            mark = " [pinned]" if e.filename in pinned_files else ""
            print(f"{i:4d}. {e.label}{mark}")
    return 0


def cmd_refresh(cfg: MusicConfig, args: argparse.Namespace) -> int:
    names = args.playlist or [p.stem for p in sorted(cfg.playlists_dir.glob("*.m3u8"))]
    res = refresh_players(cfg, names, dry_run=args.dry_run)
    _emit(
        args,
        {"playlists": names, "refreshed": res},
        f"Refreshed {len(names)} playlist(s): cliamp={res['cliamp']}, rmpc={res['rmpc']}",
    )
    return 0


def cmd_unpin(cfg: MusicConfig, args: argparse.Namespace) -> int:
    safe = resolve_playlist_name(cfg.playlists_dir, args.playlist)
    removed = unpin_track(cfg.state_dir, safe, args.filename)
    if not removed:
        log.warning("Not found in manifest: %s / %s", safe, args.filename)
        return 1
    _emit(args, {"playlist": safe, "unpinned": args.filename}, f"Unpinned {args.filename} from {safe}.")
    return 0


READ_ONLY_COMMANDS = frozenset({"diff", "stats", "list", "ls"})

COMMANDS: dict[str, Callable[[MusicConfig, argparse.Namespace], int]] = {
    "add": cmd_add,
    "batch": cmd_batch,
    "import": cmd_batch,
    "recommend": cmd_recommend,
    "rec": cmd_recommend,
    "merge": cmd_merge,
    "dedupe": cmd_dedupe,
    "slice": cmd_slice,
    "subplaylist": cmd_slice,
    "shuffle": cmd_shuffle,
    "diff": cmd_diff,
    "stats": cmd_stats,
    "remove": cmd_remove,
    "rm": cmd_remove,
    "list": cmd_list,
    "ls": cmd_list,
    "refresh": cmd_refresh,
    "unpin": cmd_unpin,
}


def run_command(cfg: MusicConfig, args: argparse.Namespace) -> int:
    """Dispatch `args.command`, holding the library lock for every mutating command."""
    handler = COMMANDS.get(args.command)
    if handler is None:
        return EXIT_USAGE
    if args.command in READ_ONLY_COMMANDS or args.dry_run:
        return handler(cfg, args)
    with library_lock(cfg.state_dir, timeout=args.lock_timeout):
        return handler(cfg, args)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns the process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.verbose, args.quiet)
    cfg = load_config(args.config)
    try:
        return run_command(cfg, args)
    except LibraryBusyError as exc:
        log.error("%s", exc)
        return EXIT_BUSY
    except ManifestError as exc:
        log.error("%s", exc)
        return EXIT_PARTIAL
    except FileNotFoundError as exc:
        log.error("%s", exc)
        return EXIT_USAGE
    except InterruptedError as exc:
        log.error("%s", exc)
        return EXIT_PARTIAL

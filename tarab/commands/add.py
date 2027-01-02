"""`tarab add`: download or reuse a track and insert it into playlists."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
from typing import Any

from ..core.adding import position_for_new
from ..core.config import MusicConfig
from ..core.fsutil import file_named
from ..core.models import TrackResult
from ..core.naming import AUDIO_EXTENSIONS
from ..download import SPOTDL, YOUTUBE, NoSameSongError, refusal, resolve_and_download, way_out
from ..errors import EXIT_PARTIAL, UsageError
from ..ops.duplicates import DuplicatePolicy
from ..ops.edit import add_track
from ..ops.playlists import Wanted, check_targets
from ..ops.tracks import counted, localize, still_there
from ..ops.transform import insert_entries
from ..query.text import read_tracks
from ..services.song_address import video_id_of
from ..services.suggestions import choice_pictures
from ..ui.prompt import ask_duplicate_policy
from .args import add_dup_flags, add_no_pin, add_no_refresh, add_position, add_target_playlists, dup_mode
from .base import CommandSpec, Context, register
from .merge import run_merge

log = logging.getLogger("tarab")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `add`."""
    p.add_argument(
        "query",
        nargs="?",
        default="",
        help="YouTube URL, Spotify URL, local file, or 'Artist - Title' (omit to read songs from stdin)",
    )
    p.add_argument("-a", "--artist", default="", help="Artist name")
    p.add_argument("-t", "--title", default="", help="Song title")
    p.add_argument(
        "--from-playlist",
        nargs="+",
        default=[],
        metavar="SRC",
        help="Add all songs from existing playlists",
    )
    add_target_playlists(p, required=True, help_text="Target playlists")
    add_position(p, "Position: 'start', 'end', or 1-based index")
    add_dup_flags(p)
    search = p.add_mutually_exclusive_group()
    search.add_argument("--yt", action="store_true", help="Search on YouTube only, not with spotDL")
    search.add_argument("--no-fallback-yt", action="store_true", help="Search with spotDL only")
    add_no_pin(p)
    add_no_refresh(p)


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for a song beside playlists: only these would be added."""
    if args.from_playlist and (args.query or args.artist or args.title):
        raise UsageError("Add either a song or the songs of --from-playlist.")


def add_piped(ctx: Context) -> int:
    """`PRODUCER | tarab add -p NAME`: add every track read from stdin, in order."""
    args, place = ctx.args, position_for_new(ctx.cfg, ctx.args.at)
    tracks, wanted = read_tracks(ctx.store), Wanted(ctx.store, args.playlist)
    entries, refused = localize(
        ctx.store, tracks, ctx.dry_run, ctx.progress(len(tracks)), ctx.changing, playlist=args.playlist[0]
    )
    with ctx.changing():
        wanted.look()
        entries = entries if ctx.dry_run else still_there(ctx.store, entries)
        results = {
            name: insert_entries(
                ctx.store,
                name,
                entries,
                position=place,
                dup_mode=dup_mode(args, default="skip"),
                pin=not args.no_pin,
                dry_run=ctx.dry_run,
            )
            for name in args.playlist
        }
        refreshed = ctx.refresh(args.playlist)
    ctx.out.emit(
        {
            "results": results,
            **counted(refused),
            "refreshed": refreshed,
        },
        "\n".join(f"{n}: added {r['added']}, skipped {r['skipped']}" for n, r in results.items()),
    )
    return EXIT_PARTIAL if refused else 0


def _add_to_targets(
    ctx: Context, track: TrackResult, policy: DuplicatePolicy, place: str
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
            position=place,
            on_duplicate=effective,
            pin=not ctx.args.no_pin,
            dry_run=ctx.dry_run,
        )
        results.append({"playlist": name, "status": status, "position": pos})
        if status in ("added", "moved"):
            changed.append(raw_name)
    return results, changed


def _add_covers(ctx: Context, choices: list[dict[str, Any]]) -> None:
    """Give each choice the picture of its video, for programs that show them."""
    idents = {choice["url"]: video_id_of(choice["url"]) for choice in choices}
    pictures = choice_pictures(ctx.cfg.state_dir, [ident for ident in idents.values() if ident])
    for choice in choices:
        choice["cover"] = pictures.get(idents[choice["url"]])


def _show_choices(ctx: Context, song: str, error: NoSameSongError) -> int:
    """Nothing is the song: the closest results, each with the link that adds it all the same."""
    log.error("%s", error, extra=way_out(error, ctx.args.playlist[0]))
    lines = [f"  {c.title} - {c.channel}{f' ({c.why})' if c.why else ''}\n    {c.url}" for c in error.choices]
    row = {**refusal(song, error), "playlist": ctx.args.playlist[0]}
    if ctx.out.json_mode and not ctx.dry_run:
        _add_covers(ctx, row["choices"])
    ctx.out.missing = 1
    ctx.out.emit(
        {"track": None, "choices": row["choices"], "not_downloaded": [row]},
        "\n".join(
            [
                "Nothing was downloaded.",
                *(["  Each of these can be added by its link:"] if lines else []),
                *lines,
            ]
        ),
    )
    return EXIT_PARTIAL


def _refuse_path(cfg: MusicConfig, query: str) -> None:
    """Raises `UsageError` for a folder, or a file that is not there: neither is anything to search for."""
    path = os.path.expanduser(query)
    is_path = os.path.isabs(path) or query.startswith(("./", "../", ".\\", "..\\"))
    if is_path and os.path.isdir(path):
        raise UsageError(f"{query} is a folder, and only one song can be added here.", action="add_songs")
    is_song = "://" not in query and Path(query).suffix.lower() in AUDIO_EXTENSIONS
    if (is_path or is_song) and not file_named(query) and not file_named(cfg.tracks_dir / query):
        raise UsageError(f"There is no file {query}.")


def _get(ctx: Context) -> TrackResult:
    """The one song that the arguments name, from the library or downloaded."""
    args, tracker = ctx.args, ctx.progress()
    _refuse_path(ctx.cfg, args.query)
    track = resolve_and_download(
        ctx.cfg,
        query=args.query,
        artist=args.artist,
        title=args.title,
        searches=(YOUTUBE,) if args.yt else (SPOTDL,) if args.no_fallback_yt else (SPOTDL, YOUTUBE),
        dry_run=ctx.dry_run,
        on_progress=tracker.update,
    )
    tracker.finish(detail=track.path.name)
    return track


def run(ctx: Context) -> int:
    """Execute `add`."""
    args = ctx.args
    check(args)
    policy = dup_mode(args, default="ask")
    check_targets(ctx.store, args.playlist)
    if not (args.query or args.artist or args.title or args.from_playlist):
        return add_piped(ctx)
    if args.from_playlist:
        with ctx.changing():
            return run_merge(ctx, args.from_playlist, args.playlist, policy)

    place, wanted = position_for_new(ctx.cfg, args.at), Wanted(ctx.store, args.playlist)
    try:
        track = _get(ctx)
    except NoSameSongError as exc:
        return _show_choices(ctx, args.query or f"{args.artist} - {args.title}".strip(" -"), exc)

    with ctx.changing():
        wanted.look()
        results, changed = _add_to_targets(ctx, track, policy, place)
        refreshed = ctx.refresh(changed)
    lines = [f"Song: {track.path.name} ({'reused' if track.reused else 'downloaded'})"]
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
        "Download/reuse a song (or --from-playlist) and add it to playlists",
        configure,
        run,
        locks_itself=True,
        check=check,
        title=lambda args: (
            f"Add {args.query or ' - '.join(filter(None, (args.artist, args.title))) or ', '.join(args.from_playlist) or 'songs'} to {', '.join(args.playlist)}"
        ),
        kind="task",
    )
)

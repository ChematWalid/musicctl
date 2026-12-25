"""`musicctl recommend`: YouTube Music radio recommendations."""

from __future__ import annotations

import argparse
import logging
from typing import Any

from ..core.merged import merged_files
from ..download.local import TrackIndex
from ..errors import EXIT_PARTIAL, UsageError
from ..ops.playlists import Wanted
from ..ops.tracks import counted
from ..query.sources import add_seed_options, recommend
from ..services import suggestions
from ..services.recommend import next_available_playlist_name
from ..services.suggestions import Recommendation
from ..ui.plural import count
from .args import add_dup_flags, add_no_pin, add_no_refresh, add_position
from .base import CommandSpec, Context, register
from .recommend_daily import include_earlier, keep, make_daily, show_days
from .recommend_save import download, save

log = logging.getLogger("musicctl")

DEFAULT_SIZE = 15
ACTIONS = {
    "last": "the songs found last",
    "days": "the daily playlists",
    "keep": "make a daily playlist an ordinary one, which stays",
    "dismiss": "do not recommend these songs again",
    "restore": "the reverse of dismiss",
}
TAKE_URLS = ("dismiss", "restore")


def configure(p: argparse.ArgumentParser) -> None:
    """
    Arguments for `recommend`.

    Without a default for `size`, `--daily` can tell whether it was given, and has one of its own.
    """
    p.add_argument(
        "action",
        nargs="?",
        choices=tuple(ACTIONS),
        metavar="ACTION",
        help="; ".join(f"{name}: {what}" for name, what in ACTIONS.items()) + " (default: find new songs)",
    )
    p.add_argument(
        "urls",
        nargs="*",
        metavar="VALUE",
        help="For dismiss and restore: addresses of songs; for keep: a weekday (default: the newest)",
    )
    add_seed_options(p)
    p.set_defaults(size=None)
    _add_targets(p)
    _add_days(p)


def _add_days(p: argparse.ArgumentParser) -> None:
    """What `days` and `keep` take."""
    p.add_argument(
        "--include-earlier",
        action="store_true",
        help='With days: when `daily_after` is "delete", the days that are there now go with their songs too',
    )
    p.add_argument(
        "--as",
        dest="keep_as",
        default="",
        metavar="NAME",
        help="With keep: the name of the playlist (default: one with the date)",
    )


def _add_targets(p: argparse.ArgumentParser) -> None:
    """Where the songs go."""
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
        help="Download songs into '<Weekday> Recommendation', in place of last week's "
        "(size: [recommend] daily_size)",
    )
    p.add_argument(
        "--refresh-cache",
        action="store_true",
        help="Find others than the last ones, from what you play and like; for `musicctl home`",
    )
    p.add_argument("--if-due", action="store_true", help="With --daily: only if today's is not there yet")
    p.add_argument(
        "-p",
        "--playlist",
        nargs="+",
        default=[],
        metavar="DEST",
        help="Add recommendations directly to playlists",
    )
    add_position(p, "Insert position when using -p/--playlist")
    add_dup_flags(p)
    add_no_pin(p)
    add_no_refresh(p)


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for arguments that do not fit together."""
    if args.action == "keep":
        if len(args.urls) > 1:
            raise UsageError("`recommend keep` takes one day.")
    elif bool(args.urls) != (args.action in TAKE_URLS):
        raise UsageError(f"Use `recommend {'|'.join(TAKE_URLS)} URL...`; the others take no address.")
    if args.if_due and not args.daily:
        raise UsageError("--if-due goes with --daily.")
    if args.daily and args.save:
        raise UsageError("--daily has a name of its own for the playlist: it does not go with --save.")
    if args.action and (args.daily or args.save or args.playlist):
        raise UsageError(f"`recommend {args.action}` finds no songs: leave out --daily, --save and -p.")
    if args.keep_as and args.action != "keep":
        raise UsageError("--as goes with `recommend keep`.")
    if args.include_earlier and args.action != "days":
        raise UsageError("--include-earlier goes with `recommend days`.")
    if args.refresh_cache and (args.daily or args.save or args.playlist or args.action):
        raise UsageError("--refresh-cache only finds songs: it goes with none of the other actions.")


def run(ctx: Context) -> int:
    """
    Execute `recommend`: print, save to a new playlist, and/or add to playlists.

    What it is based on goes to stderr: stdout may feed `musicctl add`.
    """
    args = ctx.args
    check(args)
    if args.action:
        return _act(ctx)
    if args.daily:
        return make_daily(ctx)
    args.size = DEFAULT_SIZE if args.size is None else args.size
    before = suggestions.last(ctx.cfg.state_dir) if args.refresh_cache else []
    seeds, recs = recommend(ctx.cfg, ctx.store, args, skip=[song.label for song in before])
    if not recs:
        log.warning("No new recommendations found.")
        return EXIT_PARTIAL
    if not args.save and not args.playlist:
        if not ctx.dry_run:
            suggestions.keep(ctx.cfg.state_dir, recs)
        log.info("Seeds: %s", ", ".join(s["text"] for s in seeds))
        return _show(ctx, recs, {"seeds": [s["text"] for s in seeds]})

    wanted = Wanted(ctx.store, args.playlist)
    entries, refused = download(ctx, recs, args.save or args.playlist[0])
    with ctx.changing():
        wanted.look()
        name = next_available_playlist_name(ctx.store, args.save, args.overwrite) if args.save else ""
        entries = save(ctx, entries, name, replace=args.overwrite)
        targets = [*filter(None, [name]), *args.playlist]
        refreshed = ctx.refresh(targets)
    ctx.out.emit(
        {
            "playlists": targets,
            "downloaded": len(entries),
            **counted(refused),
            "refreshed": refreshed,
        },
        f"Recommendations saved to {', '.join(targets)} ({count(len(entries), 'song')}, {counted(refused)['failed']} failed).",
    )
    return EXIT_PARTIAL if refused and not entries else 0


def _show(ctx: Context, songs: list[Recommendation], more: dict[str, Any]) -> int:
    lines = [f"{i:2d}. {song.label}  ({song.url})" for i, song in enumerate(songs, start=1)]
    tracks = ctx.cfg.tracks_dir
    names = [path.name for path in tracks.iterdir()] if songs and tracks.is_dir() else []
    library = TrackIndex(names, merged_files(ctx.cfg))
    rows = [suggestions.row(ctx.cfg, song, library) for song in songs]
    ctx.out.emit(more | {"recommendations": rows}, "\n".join(lines))
    return 0


def _act(ctx: Context) -> int:
    state_dir, urls = ctx.cfg.state_dir, ctx.args.urls
    if ctx.args.action == "last":
        songs = suggestions.last(state_dir)
        if not songs:
            why = "Nothing was recommended yet. Recommendations start from what you play and like."
            log.info(why, extra={"action": "choose_taste"})
        return _show(ctx, songs, {})
    if ctx.args.action == "days":
        return include_earlier(ctx) if ctx.args.include_earlier else show_days(ctx)
    if ctx.args.action == "keep":
        return keep(ctx)
    if not ctx.dry_run:
        change = suggestions.dismiss if ctx.args.action == "dismiss" else suggestions.restore
        urls = change(state_dir, urls)
    done = "not recommended again" if ctx.args.action == "dismiss" else "may be recommended again"
    ctx.out.emit({"urls": urls}, f"{count(len(urls), 'song')}: {done}.")
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" when it only prints)."""
    if args.action == "keep":
        return f"Keep {next(iter(args.urls), 'the newest day')} as a playlist"
    if args.include_earlier:
        return "Change which daily playlists go with their songs"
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
        title=title,
        kind="task",
        check=check,
    )
)

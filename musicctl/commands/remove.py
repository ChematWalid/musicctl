"""`musicctl remove`: remove tracks by index or substring."""

from __future__ import annotations

import argparse
import logging

from ..errors import EXIT_PARTIAL, EXIT_USAGE
from ..ops.edit import remove_tracks
from ..ops.tracks import remove_files
from ..query.text import read_tracks
from .args import add_no_refresh
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `remove`."""
    p.add_argument(
        "first",
        nargs="?",
        default="",
        metavar="PLAYLIST",
        help="The playlist; with -p, the song instead (left out: songs from stdin)",
    )
    p.add_argument(
        "second",
        nargs="?",
        default="",
        metavar="SONG",
        help="The song: its position in the playlist, or a part of its name",
    )
    p.add_argument("-p", "--playlist", nargs="+", default=[], metavar="NAME", help="Target playlists")
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `remove`. Returns 1 when nothing matched."""
    args = ctx.args
    piped = {t.filename for t in read_tracks(ctx.store)} if args.playlist and not args.first else None
    if args.playlist:
        playlists, target = list(args.playlist), args.first
    elif args.second:
        playlists, target = [args.first], args.second
    else:
        log.error("Name the playlist before the song, or with -p/--playlist.")
        return EXIT_USAGE

    for pl in playlists:
        ctx.store.load_required(ctx.store.resolve(pl))
    removed_by_playlist: dict[str, list[str]] = {}
    for pl in playlists:
        if piped is None:
            removed = remove_tracks(ctx.store, pl, target, dry_run=ctx.dry_run)
        else:
            removed = remove_files(ctx.store, pl, piped, dry_run=ctx.dry_run)
        if removed:
            removed_by_playlist[pl] = removed
        else:
            log.warning("No matching songs found for '%s' in '%s'.", target or "stdin", pl)

    if not removed_by_playlist:
        return EXIT_PARTIAL
    ctx.refresh(list(removed_by_playlist))
    lines = [f"Removed from {pl}: {', '.join(names)}" for pl, names in removed_by_playlist.items()]
    ctx.out.emit({"target": target, "removed": removed_by_playlist}, "\n".join(lines))
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run."""
    if args.playlist:
        return f"Remove {args.first or 'songs'} from {', '.join(args.playlist)}"
    return f"Remove {args.second or 'songs'} from {args.first or 'a playlist'}"


COMMAND = register(
    CommandSpec(
        "remove",
        "Remove a song from one or more playlists",
        configure,
        run,
        aliases=("rm",),
        title=title,
    )
)

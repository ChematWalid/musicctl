"""`musicctl remove`: remove tracks by index or substring."""

from __future__ import annotations

import argparse
import logging

from ..errors import EXIT_PARTIAL, EXIT_USAGE
from ..ops.edit import remove_tracks
from .args import add_no_refresh
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `remove`."""
    p.add_argument("first", help="Track index/substring (with -p), or playlist name (positional)")
    p.add_argument(
        "second", nargs="?", default="", help="Track index/substring when playlist is passed positionally"
    )
    p.add_argument("-p", "--playlist", nargs="+", default=[], metavar="NAME", help="Target playlist(s)")
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `remove`. Returns 1 when nothing matched."""
    args = ctx.args
    if args.playlist:
        playlists, target = list(args.playlist), args.first
    elif args.second:
        playlists, target = [args.first], args.second
    else:
        log.error(
            "Specify target playlist(s) with -p/--playlist, or use: musicctl remove <playlist> <target>"
        )
        return EXIT_USAGE

    removed_by_playlist: dict[str, list[str]] = {}
    for pl in playlists:
        removed = remove_tracks(ctx.store, pl, target, dry_run=ctx.dry_run)
        if removed:
            removed_by_playlist[pl] = removed
        else:
            log.warning("No matching tracks found for '%s' in '%s'.", target, pl)

    if not removed_by_playlist:
        return EXIT_PARTIAL
    ctx.refresh(list(removed_by_playlist))
    lines = [f"Removed from {pl}: {', '.join(names)}" for pl, names in removed_by_playlist.items()]
    ctx.out.emit({"target": target, "removed": removed_by_playlist}, "\n".join(lines))
    return 0


COMMAND = register(
    CommandSpec("remove", "Remove a track from one or more playlists", configure, run, aliases=("rm",))
)

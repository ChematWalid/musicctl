"""`musicctl slice`: build a sub-playlist with ranges, filters, sorting and sampling."""

from __future__ import annotations

import argparse
import logging

from ..core.positions import at_least_one
from ..errors import EXIT_USAGE
from ..ops.transform import SliceSpec, slice_into
from ..ui.plural import count
from .args import add_no_pin, add_no_refresh
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `slice`."""
    p.add_argument("source", help="Source playlist name")
    p.add_argument(
        "dest",
        nargs="?",
        default="",
        help="Name of the sub-playlist (or use --into). One that is there is replaced",
    )
    p.add_argument(
        "-o", "--out", "--into", dest="dest_flag", default="", metavar="NAME", help="Name of the sub-playlist"
    )
    p.add_argument(
        "--range", dest="range_spec", default="", metavar="A:B", help="1-based slice range (e.g. 1:50)"
    )
    p.add_argument(
        "--random", dest="random_n", type=at_least_one, default=0, metavar="N", help="Pick N random songs"
    )
    p.add_argument("--artist", default="", help="Filter by artist substring")
    p.add_argument("--match", default="", help="Filter by title/filename substring")
    p.add_argument(
        "--exclude", nargs="+", default=[], metavar="PL", help="Exclude songs present in these playlists"
    )
    p.add_argument("--sort", choices=["artist", "title", "duration"], default="", help="Sort resulting songs")
    p.add_argument("--reverse", action="store_true", help="Reverse song order")
    add_no_pin(p)
    add_no_refresh(p)


def run(ctx: Context) -> int:
    """Execute `slice`. `playlist` is the name that it was saved under, as `playlist create` has it."""
    args = ctx.args
    wanted = args.dest_flag or args.dest
    if not wanted:
        log.error("Specify destination playlist name positionally or with --into.")
        return EXIT_USAGE
    dest = ctx.store.resolve(wanted)
    spec = SliceSpec(
        range_spec=args.range_spec,
        random_n=args.random_n,
        artist=args.artist,
        match=args.match,
        exclude=tuple(args.exclude),
        sort_by=args.sort,
        reverse=args.reverse,
    )
    res = slice_into(ctx.app, args.source, dest, spec, pin=not args.no_pin, dry_run=ctx.dry_run)
    ctx.refresh([dest])
    ctx.out.emit(
        {"source": args.source, "dest": dest, "playlist": dest, **res},
        f"Created sub-playlist '{dest}' with {count(res['tracks'], 'song')}.",
    )
    return 0


COMMAND = register(
    CommandSpec(
        "slice",
        "Create a sub-playlist from another playlist",
        configure,
        run,
        aliases=("subplaylist",),
        title=lambda args: f"Create {args.dest_flag or args.dest or 'a playlist'} from {args.source}",
    )
)

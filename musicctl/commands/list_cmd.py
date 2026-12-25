"""`musicctl list`: list playlists, or the tracks of one playlist."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict, replace
from datetime import datetime

from ..core.manifest import load_manifest
from ..core.playlist_info import (
    KINDS,
    KNOWN_FROM_HISTORY,
    PLAYLIST_SORTERS,
    PlaylistInfo,
    sort_playlists,
)
from ..errors import UsageError
from ..language import expr
from ..language.syntax import Source
from ..ops.listing import all_plays, playlists_with_info
from ..smart.sorting import NEEDS_PLAYS, SORTERS, sort_tracks
from ..ui.plural import count, long_time
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `list`."""
    p.add_argument("playlist", nargs="?", default="", help="Optional playlist name to inspect")
    p.add_argument(
        "-w", "--where", default="", metavar="FILTER", help="Only matching songs, e.g. 'genre:pop plays:0'"
    )
    p.add_argument(
        "--names",
        action="store_true",
        help="Print playlist names only, one per line (for scripts); also with --sort, --kind and --reverse",
    )
    p.add_argument(
        "--playlists",
        action="store_true",
        help="List playlists, not songs: --sort, --kind, --reverse and --with plays then are about those",
    )
    p.add_argument(
        "--kind", choices=KINDS, help=f"With --playlists or --names, only these: {', '.join(KINDS)}"
    )
    p.add_argument(
        "--sort",
        choices=sorted({*SORTERS, *PLAYLIST_SORTERS}),
        metavar="KEY",
        help=f"Songs by {', '.join(sorted(SORTERS))}; with --playlists by {', '.join(sorted(PLAYLIST_SORTERS))}",
    )
    p.add_argument("--reverse", action="store_true", help="The other way round; what is not known stays last")
    p.add_argument(
        "--with", dest="extra", choices=["plays"], help="Also read the history, for `plays` and `last_played`"
    )
    expr.add_field_options(p)


def selection(args: argparse.Namespace) -> expr.Predicate | None:
    """
    The filter from `--where` and the field options (None: nothing asks for more than the plain list).

    Raises:
        UsageError: For options that do not fit together.
    """
    where, fields = expr.parse(args.where), expr.field_options(args)
    if args.playlists or args.names:
        if args.playlist or args.where or fields:
            option = "--names" if args.names else "--playlists"
            raise UsageError(f"{option} lists playlists: it takes no playlist and no filter for songs.")
        if args.sort and args.sort not in PLAYLIST_SORTERS:
            raise UsageError(f"Playlists cannot be sorted by {args.sort} ({', '.join(PLAYLIST_SORTERS)}).")
        return None
    if args.kind or (args.sort and args.sort not in SORTERS):
        option = "--kind" if args.kind else f"--sort {args.sort}"
        raise UsageError(f"{option} is about playlists: it needs --playlists or --names.")
    if not (args.where or fields or args.sort or args.reverse or args.extra):
        return None
    keeps = expr.check(fields, Source(""))
    return lambda c, ctx: where(c, ctx) and keeps(c, ctx)


def _select(ctx: Context, keeps: expr.Predicate) -> int:
    """
    List the tracks that pass `keeps`, sorted if that is asked for.

    The numbers are those in the whole playlist, for `remove` and `playlist move/drop`; a song may be there
    twice.
    """
    from ..query.base import Run
    from ..query.sources import library
    from ..query.text import track_table

    args, store = ctx.args, ctx.store
    state = Run(ctx.app, progress=ctx.steps())
    pool = library(state, *([args.playlist] if args.playlist else []))
    tracks = [t for t in pool if keeps(t, state.ctx)]
    with_plays = args.extra == "plays" or args.sort in NEEDS_PLAYS
    if with_plays:
        state.ctx.fill_plays(tracks)
    state.close()
    if not args.playlist:
        sort_tracks(tracks, args.sort or "", args.reverse)
        ctx.out.emit(*track_table(tracks, state.ctx.liked, with_plays=with_plays))
        return 0
    found = {t.filename: t for t in tracks}
    entries = enumerate(store.load(store.resolve(args.playlist)), start=1)
    hits = [(i, replace(found[e.filename])) for i, e in entries if e.filename in found]
    position = {id(t): i for i, t in hits}
    tracks = [t for _i, t in hits]
    sort_tracks(tracks, args.sort or "", args.reverse)
    ctx.out.emit(*track_table(tracks, state.ctx.liked, [position[id(t)] for t in tracks], with_plays))
    return 0


def _playlists(ctx: Context) -> int:
    """List the playlists."""
    args = ctx.args
    with_plays = args.extra == "plays" or args.sort in KNOWN_FROM_HISTORY
    found = [
        p
        for p in playlists_with_info(ctx.app, all_plays(ctx.app) if with_plays else None)
        if args.kind in (None, p.kind)
    ]
    if args.sort:
        sort_playlists(found, args.sort, args.reverse)
    elif args.reverse:
        found.reverse()
    if not found and not args.kind:
        log.info("There are no playlists yet.", extra={"action": "add_song"})
    if args.names:
        return _names(ctx, [p.name for p in found])
    ctx.out.emit([asdict(p) for p in found], "\n".join(map(_in_words, found)))
    return 0


def _names(ctx: Context, names: list[str]) -> int:
    ctx.out.emit_text(names, "".join(f"{name}\n" for name in names))
    return 0


def _in_words(p: PlaylistInfo) -> str:
    """`Gym: 20 tracks, 1 h 5 min, 142 plays, last played 2026-12-20 (3 pinned)`, as far as it is known."""
    parts = [count(p.tracks, "song")]
    if p.duration:
        parts.append(("about " if p.untimed else "") + long_time(p.duration))
    if p.plays is not None:
        parts.append(count(p.plays, "play") if p.last_played else "never played")
    if p.last_played:
        parts.append(f"last played {datetime.fromtimestamp(p.last_played):%Y-%m-%d}")
    if p.favourite:
        parts.append("at the top")
    return f"{p.name}: {', '.join(parts)}" + (f" ({p.pinned} pinned)" if p.pinned else "")


def run(ctx: Context) -> int:
    """Execute `list`."""
    args, store = ctx.args, ctx.store
    keeps = selection(args)
    if args.names and not (args.kind or args.sort or args.reverse):
        return _names(ctx, store.names())
    if keeps:
        return _select(ctx, keeps)
    if not ctx.args.playlist:
        return _playlists(ctx)
    name = store.resolve(ctx.args.playlist)
    entries = store.load_required(name)
    pinned = {e.get("file") for e in load_manifest(ctx.cfg.state_dir).get(name, [])}
    rows = [
        {
            "index": i,
            "label": e.label,
            "file": e.filename,
            "duration": e.duration,
            "pinned": e.filename in pinned,
        }
        for i, e in enumerate(entries, start=1)
    ]
    if not rows:
        log.info("%s is empty.", name, extra={"action": "add_song"})
    text = "\n".join(f"{r['index']:4d}. {r['label']}" + (" [pinned]" if r["pinned"] else "") for r in rows)
    ctx.out.emit(rows, text)
    return 0


COMMAND = register(
    CommandSpec(
        "list",
        "List playlists or songs inside a playlist",
        configure,
        run,
        aliases=("ls",),
        mutates=False,
        check=lambda args, interactive: selection(args),
    )
)

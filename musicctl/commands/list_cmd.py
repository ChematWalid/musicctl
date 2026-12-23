"""`musicctl list`: list playlists, or the tracks of one playlist."""

from __future__ import annotations

import argparse
import logging
from dataclasses import replace

from ..core.manifest import load_manifest
from ..errors import EXIT_USAGE
from ..language import expr
from ..language.syntax import Source
from ..query.base import Run
from ..query.sources import library
from ..query.text import track_table
from ..smart.sorting import NEEDS_PLAYS, SORTERS, sort_tracks
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `list`."""
    p.add_argument("playlist", nargs="?", default="", help="Optional playlist name to inspect")
    p.add_argument(
        "-w", "--where", default="", metavar="FILTER", help="Only matching tracks, e.g. 'genre:pop plays:0'"
    )
    p.add_argument(
        "--names", action="store_true", help="Print playlist names only, one per line (for scripts)"
    )
    p.add_argument("--sort", choices=sorted(SORTERS), metavar="KEY", help=f"By {', '.join(sorted(SORTERS))}")
    p.add_argument("--reverse", action="store_true", help="The other way round; what is not known stays last")
    p.add_argument(
        "--with", dest="extra", choices=["plays"], help="Also read the history, for `plays` and `last_played`"
    )
    expr.add_field_options(p)


def selection(args: argparse.Namespace) -> expr.Predicate | None:
    """The filter from `--where` and the field options (None: nothing asks for more than the plain list)."""
    where, fields = expr.parse(args.where), expr.field_options(args)
    if not (args.where or fields or args.sort or args.reverse or args.extra):
        return None
    keeps = expr.check(fields, Source(""))
    return lambda c, ctx: where(c, ctx) and keeps(c, ctx)


def _select(ctx: Context, keeps: expr.Predicate) -> int:
    """List the tracks that pass `keeps`, sorted if that is asked for."""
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
        ctx.out.emit(*track_table(tracks, with_plays=with_plays))
        return 0
    # Numbered as in the whole playlist, for `remove` and `playlist move/drop`; a song may be there twice.
    found = {t.filename: t for t in tracks}
    entries = enumerate(store.load(store.resolve(args.playlist)), start=1)
    hits = [(i, replace(found[e.filename])) for i, e in entries if e.filename in found]
    position = {id(t): i for i, t in hits}
    tracks = [t for _i, t in hits]
    sort_tracks(tracks, args.sort or "", args.reverse)
    ctx.out.emit(*track_table(tracks, [position[id(t)] for t in tracks], with_plays))
    return 0


def run(ctx: Context) -> int:
    """Execute `list`."""
    store = ctx.store
    if ctx.args.names:
        print("\n".join(store.names()))
        return 0
    if keeps := selection(ctx.args):
        return _select(ctx, keeps)
    manifest = load_manifest(ctx.cfg.state_dir)
    if not ctx.args.playlist:
        rows = [
            {"name": name, "tracks": len(store.load(name)), "pinned": len(manifest.get(name, []))}
            for name in store.names()
        ]
        text = "\n".join(
            f"{r['name']}: {r['tracks']} tracks" + (f" ({r['pinned']} pinned)" if r["pinned"] else "")
            for r in rows
        )
        ctx.out.emit(rows, text)
        return 0

    name = store.resolve(ctx.args.playlist)
    if not store.exists(name):
        log.error("Playlist not found: %s", store.index_path(name))
        return EXIT_USAGE
    entries = store.load(name)
    pinned = {e.get("file") for e in manifest.get(name, [])}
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
    text = "\n".join(f"{r['index']:4d}. {r['label']}" + (" [pinned]" if r["pinned"] else "") for r in rows)
    ctx.out.emit(rows, text)
    return 0


COMMAND = register(
    CommandSpec(
        "list",
        "List playlists or tracks inside a playlist",
        configure,
        run,
        aliases=("ls",),
        mutates=False,
        check=lambda args, interactive: selection(args),
    )
)

"""`musicctl list`: list playlists, or the tracks of one playlist."""

from __future__ import annotations

import argparse
import logging

from ..core.manifest import load_manifest
from ..errors import EXIT_USAGE
from ..query import expr
from ..query.stages import Run, library
from ..query.syntax import Source
from ..query.text import track_table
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
    expr.add_field_options(p)


def selection(args: argparse.Namespace) -> expr.Predicate | None:
    """The filter from `--where` and the field options (None: none was given)."""
    where, fields = expr.parse(args.where), expr.field_options(args)
    if not args.where and not fields:
        return None
    keeps = expr.check(fields, Source(""))
    return lambda c, ctx: where(c, ctx) and keeps(c, ctx)


def run(ctx: Context) -> int:
    """Execute `list`."""
    store = ctx.store
    if ctx.args.names:
        print("\n".join(store.names()))
        return 0
    if keeps := selection(ctx.args):
        state = Run(ctx.app, progress=ctx.steps())
        pool = library(state, *([ctx.args.playlist] if ctx.args.playlist else []))
        tracks = [t for t in pool if keeps(t, state.ctx)]
        state.close()
        positions = None
        if ctx.args.playlist:  # numbered as in the whole playlist, for `remove` and `playlist move/drop`
            found = {t.filename: t for t in tracks}
            listed = enumerate(store.load(store.resolve(ctx.args.playlist)), start=1)
            hits = [(i, found[e.filename]) for i, e in listed if e.filename in found]
            positions, tracks = [i for i, _t in hits], [t for _i, t in hits]
        ctx.out.emit(*track_table(tracks, positions))
        return 0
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

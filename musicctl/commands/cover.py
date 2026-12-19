"""`musicctl cover`: the embedded album art of tracks, as image files."""

from __future__ import annotations

import argparse

from ..services.covers import covers
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `cover`."""
    p.add_argument("files", nargs="+", metavar="FILE", help="File name in Tracks/")


def run(ctx: Context) -> int:
    """Execute `cover`."""
    names = ctx.args.files
    rows = [
        {"file": name, "cover": str(path) if path else None}
        for name, path in zip(names, covers(ctx.cfg, names), strict=True)
    ]
    ctx.out.emit(rows, "\n".join(f"{r['file']}: {r['cover'] or 'no cover'}" for r in rows))
    return 0


COMMAND = register(
    CommandSpec(
        "cover", "Show where the cover art of tracks is, as image files", configure, run, mutates=False
    )
)

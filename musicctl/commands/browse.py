"""`musicctl browse`: pick tracks with fzf and print them (pipe into `add`, `remove`...) or play them."""

from __future__ import annotations

import argparse

from ..errors import UsageError
from ..language import expr
from ..query.base import Run
from ..query.sources import library, matching, pick
from ..query.text import track_table
from ..ui.picker import can_pick_tracks
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `browse`."""
    p.add_argument("playlist", nargs="*", help="Playlists to browse (default: the whole library)")
    p.add_argument(
        "-w", "--where", default="", metavar="FILTER", help="Only matching tracks, e.g. 'genre:rap'"
    )


def run(ctx: Context) -> int:
    """Execute `browse`. Returns 130 when cancelled."""
    if not can_pick_tracks():
        raise UsageError("browse needs a terminal and fzf.")
    state = Run(ctx.app, progress=ctx.steps())
    tracks = library(state, *ctx.args.playlist)
    if ctx.args.where:
        tracks = matching(tracks, ctx.args.where, state)
    picked = pick(tracks, state)
    if not picked:
        return 130
    ctx.out.emit(*track_table(picked, state.ctx.liked))
    return 0


COMMAND = register(
    CommandSpec(
        "browse",
        "Pick tracks interactively (fzf) with a tag and lyrics preview",
        configure,
        run,
        mutates=False,
        interactive=("*",),
        check=lambda args, interactive: expr.parse(args.where),
    )
)

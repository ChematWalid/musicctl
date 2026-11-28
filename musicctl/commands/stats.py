"""`musicctl stats`: library size and listening statistics."""

from __future__ import annotations

import argparse

from ..services.stats import gather_library_stats
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `stats`."""
    p.add_argument("--top", type=int, default=10, help="Number of top tracks/artists to show (default: 10)")


def run(ctx: Context) -> int:
    """Execute `stats`."""
    st = gather_library_stats(ctx.cfg, ctx.store, top_n=ctx.args.top)
    lines = [
        f"Tracks dir:    {st['tracks_dir']} ({st['unique_tracks']} files, {st['total_mib']} MiB)",
        f"Playlists:     {len(st['playlists'])}",
        *(f"  - {p['name']}: {p['tracks']} tracks" for p in st["playlists"]),
        f"Cliamp plays:  {st['total_plays']} recorded",
    ]
    if st["top_artists"]:
        lines.append("Top artists:")
        lines += [f"  {a['plays']:3d}x  {a['artist']}" for a in st["top_artists"]]
    if st["top_tracks"]:
        lines.append("Top tracks:")
        lines += [f"  {t['plays']:3d}x  {t['track']}" for t in st["top_tracks"]]
    ctx.out.emit(st, "\n".join(lines))
    return 0


COMMAND = register(
    CommandSpec("stats", "Show library and cliamp listening history stats", configure, run, mutates=False)
)

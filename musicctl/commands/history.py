"""`musicctl history`: recent plays from any history provider."""

from __future__ import annotations

import argparse

from ..history import HISTORY
from .args import history_source
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `history`."""
    p.add_argument(
        "--source",
        choices=HISTORY.names(),
        default=None,
        help="History provider (default: [history] source or cliamp)",
    )
    p.add_argument("-l", "--limit", type=int, default=20, help="How many recent plays to show (default: 20)")


def run(ctx: Context) -> int:
    """Execute `history`."""
    source = history_source(ctx)
    plays = HISTORY.get(source).plays(ctx.cfg)[-ctx.args.limit :][::-1]
    rows = [
        {
            "played_at": p.played_at.astimezone().isoformat(),
            "artist": p.artist,
            "title": p.title,
            "player": p.player,
        }
        for p in plays
    ]
    text = (
        "\n".join(f"{p.played_at.astimezone():%Y-%m-%d %H:%M}  {p.label}" for p in plays)
        or f"No plays from {source}."
    )
    ctx.out.emit({"source": source, "plays": rows}, text)
    return 0


COMMAND = register(
    CommandSpec("history", "Show recent plays (cliamp, ListenBrainz, Last.fm)", configure, run, mutates=False)
)

"""`musicctl refresh`: make every enabled player reload the playlists."""

from __future__ import annotations

import argparse

from ..ui.plural import count
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `refresh`."""
    p.add_argument(
        "-p", "--playlist", nargs="*", default=[], metavar="NAME", help="Playlists to refresh (default: all)"
    )


def run(ctx: Context) -> int:
    """Execute `refresh`."""
    names = [ctx.store.resolve(name) for name in ctx.args.playlist] or ctx.store.names()
    for name in names:
        ctx.store.load_required(name)
    res = ctx.app.refresh(names, dry_run=ctx.dry_run)
    done, missed = [name for name, ok in res.items() if ok], [name for name, ok in res.items() if not ok]
    text = (
        f"Refreshed {count(len(names), 'playlist')} in {', '.join(done)}."
        if done
        else "No player was refreshed."
    )
    if missed and not ctx.dry_run:
        text += f" Not there, or not complete: {', '.join(missed)}."
    ctx.out.emit({"playlists": names, "refreshed": res}, text)
    return 0


COMMAND = register(
    CommandSpec(
        "refresh",
        "Refresh players (cliamp, MPD...) from current .m3u8 files",
        configure,
        run,
        title="Refresh the players",
        kind="task",
    )
)

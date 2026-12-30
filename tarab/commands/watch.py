"""`musicctl watch`: scrobble what MPRIS players play, as it happens."""

from __future__ import annotations

import argparse

from ..services.watch import watch
from ..ui.plural import count
from .base import CommandSpec, Context, register
from .scrobble import add_targets, refresh_smart_if_idle, selected_targets


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `watch`."""
    add_targets(p)
    p.add_argument("--smart", action="store_true", help="Rebuild smart playlists after every counted play")
    p.add_argument(
        "--wait", action="store_true", help="When it runs already elsewhere, take over as soon as that ends"
    )


def run(ctx: Context) -> int:
    """Execute `watch` (until SIGTERM or Ctrl+C)."""

    def after_play() -> None:
        if ctx.args.smart:
            refresh_smart_if_idle(ctx)

    plays = watch(ctx.cfg, selected_targets(ctx), after_play, dry_run=ctx.dry_run, wait=ctx.args.wait)
    ctx.out.emit({"plays": plays}, f"Counted {count(plays, 'play')}.")
    return 0


COMMAND = register(
    CommandSpec(
        "watch",
        "Scrobble live from mpv, VLC, Audacious and cliamp (runs until stopped)",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        interactive=("*",),
    )
)

"""`musicctl unpin`: stop preserving a locally added track during spotify-sync."""

from __future__ import annotations

import argparse
import logging

from ..core.manifest import unpin_track
from ..errors import EXIT_PARTIAL
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `unpin`."""
    p.add_argument("playlist", help="Playlist name")
    p.add_argument("filename", help="Exact filename in Tracks/ (e.g. 'Artist - Title.mp3')")


def run(ctx: Context) -> int:
    """Execute `unpin`. Returns 1 when the entry was not pinned."""
    name = ctx.store.resolve(ctx.args.playlist)
    if not unpin_track(ctx.cfg.state_dir, name, ctx.args.filename):
        log.warning("Not found in manifest: %s / %s", name, ctx.args.filename)
        return EXIT_PARTIAL
    ctx.out.emit(
        {"playlist": name, "unpinned": ctx.args.filename}, f"Unpinned {ctx.args.filename} from {name}."
    )
    return 0


COMMAND = register(
    CommandSpec(
        "unpin",
        "Unpin a locally-added track from local_additions.json",
        configure,
        run,
        title=lambda args: f"Unpin {args.filename} from {args.playlist}",
    )
)

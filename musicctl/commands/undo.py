"""`musicctl undo`: restore a playlist to its state before the last change."""

from __future__ import annotations

import argparse

from ..core.merged import merged_files, repoint
from ..core.snapshots import Snapshots
from ..errors import UsageError
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `undo`."""
    p.add_argument(
        "playlist", nargs="?", default="", help="Playlist to restore (default: the most recently changed)"
    )
    p.add_argument("--list", action="store_true", help="Show available snapshots instead of restoring")
    p.add_argument("--no-refresh", action="store_true", help="Skip refreshing players")


def run(ctx: Context) -> int:
    """Execute `undo`. Undoing twice redoes (the undo itself is snapshotted)."""
    snaps = Snapshots(ctx.cfg.state_dir)
    name = ctx.store.resolve(ctx.args.playlist) if ctx.args.playlist else snaps.latest_changed()
    if name is None:
        raise UsageError("Nothing to undo yet.")
    if ctx.args.list:
        stamps = [p.stem for p in snaps.list(name)]
        ctx.out.emit(
            {"playlist": name, "snapshots": stamps},
            f"{name}: {len(stamps)} snapshot(s)\n" + "\n".join(f"  {s}" for s in stamps),
        )
        return 0
    available = snaps.list(name)
    if not available:
        raise UsageError(f"No snapshot of '{name}' to restore.")
    entries = repoint(ctx.store.codec.loads(available[-1].read_text(encoding="utf-8")), merged_files(ctx.cfg))
    ctx.store.save(name, entries, dry_run=ctx.dry_run)
    if not ctx.dry_run:
        available[-1].unlink()
    ctx.refresh([name])
    ctx.out.emit(
        {"playlist": name, "tracks": len(entries)},
        f"Restored '{name}' ({len(entries)} tracks). Run undo again to redo.",
    )
    return 0


COMMAND = register(CommandSpec("undo", "Restore a playlist to before its last change", configure, run))

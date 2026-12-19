"""`musicctl undo`: restore a playlist to its state before the last change."""

from __future__ import annotations

import argparse

from ..core.manifest import set_pins
from ..core.merged import merged_files, repoint, repoint_pins
from ..core.snapshots import Snapshots
from ..errors import UsageError
from ..remotes import REMOTES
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
    snapshot = available[-1]
    text, pins = snapshot.read_text(encoding="utf-8"), snaps.pins(snapshot)
    merged = merged_files(ctx.cfg)
    entries = repoint(ctx.store.codec.loads(text), merged)
    if text:
        ctx.store.save(name, entries, dry_run=ctx.dry_run)
        message = f"Restored '{name}' ({len(entries)} tracks). Run undo again to redo."
    else:  # the last change created it
        ctx.store.delete(name, dry_run=ctx.dry_run)
        for sink in ctx.app.sinks:
            if sink.name not in REMOTES.names():  # on a service it may be the original that was pulled
                sink.remove(ctx.cfg, name, ctx.dry_run)
        message = f"Removed '{name}', which the last change had created. Run undo again to redo."
    if not ctx.dry_run:
        if pins is not None:
            set_pins(ctx.cfg.state_dir, name, repoint_pins(pins, merged))
        snaps.drop(snapshot)
    ctx.refresh([name] if text else [])
    ctx.out.emit({"playlist": name, "tracks": len(entries), "removed": not text}, message)
    return 0


COMMAND = register(CommandSpec("undo", "Restore a playlist to before its last change", configure, run))

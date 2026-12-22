"""`musicctl undo`: restore a playlist to its state before the last change."""

from __future__ import annotations

import argparse

from ..core.manifest import set_pins
from ..core.merged import merged_files, repoint, repoint_pins
from ..core.snapshots import Snapshots
from ..errors import UsageError
from ..ops.playlists import rename
from ..ui.plural import count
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
            f"{name}: {count(len(stamps), 'snapshot')}\n" + "\n".join(f"  {s}" for s in stamps),
        )
        return 0
    available = snaps.list(name)
    if not available:
        raise UsageError(f"No snapshot of '{name}' to restore.")
    snapshot = available[-1]
    if renamed := snaps.renamed(snapshot):
        previous, leave = renamed
        rename(ctx.app, name, previous, ctx.dry_run, leave)
        if not ctx.dry_run:
            snaps.drop(snaps.root / previous / snapshot.name)
        ctx.refresh([previous])
        tracks = len(ctx.store.load(name if ctx.dry_run else previous))
        ctx.out.emit(
            {"playlist": previous, "from": name, "tracks": tracks, "removed": False},
            f"Renamed '{name}' back to '{previous}'. Run undo again to redo.",
        )
        return 0
    text, pins = snapshot.read_text(encoding="utf-8"), snaps.pins(snapshot)
    merged = merged_files(ctx.cfg)
    entries = repoint(ctx.store.codec.loads(text), merged)
    if text:
        ctx.store.save(name, entries, dry_run=ctx.dry_run)
        message = f"Restored '{name}' ({len(entries)} tracks). Run undo again to redo."
    else:  # the last change created it
        ctx.store.delete(name, dry_run=ctx.dry_run)
        ctx.app.remove_from_players(name, ctx.dry_run)
        message = f"Removed '{name}', which the last change had created. Run undo again to redo."
    if not ctx.dry_run:
        if pins is not None:
            set_pins(ctx.cfg.state_dir, name, repoint_pins(pins, merged))
        snaps.drop(snapshot)
    ctx.refresh([name] if text else [])
    ctx.out.emit({"playlist": name, "tracks": len(entries), "removed": not text}, message)
    return 0


COMMAND = register(
    CommandSpec(
        "undo",
        "Restore a playlist to before its last change",
        configure,
        run,
        title=lambda args: "" if args.list else f"Undo the last change of {args.playlist or 'a playlist'}",
    )
)

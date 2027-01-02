"""Downloading what `tarab recommend` found, into playlists."""

from __future__ import annotations

from typing import Any

from ..core.adding import position_for_new
from ..core.manifest import pin_tracks
from ..core.models import PlaylistEntry
from ..ops.tracks import localize, still_there
from ..ops.transform import insert_entries
from ..services.suggestions import Recommendation
from .args import dup_mode
from .base import Context


def download(
    ctx: Context, recs: list[Recommendation], playlist: str
) -> tuple[list[PlaylistEntry], list[dict[str, Any]]]:
    """The songs of `recs`, and those that were not downloaded; the message about these names `playlist`."""
    tracks = [r.wanted() for r in recs]
    return localize(ctx.store, tracks, ctx.dry_run, ctx.progress(len(recs)), ctx.changing, playlist=playlist)


def save(ctx: Context, entries: list[PlaylistEntry], name: str, replace: bool) -> list[PlaylistEntry]:
    """
    Put what was downloaded into the playlist `name` ("": none) and those of `-p`. The library is locked.

    With `replace`, the new songs replace the old ones in one save, so that `undo` finds the old ones.

    Returns:
        The songs that are still there. Without any, no playlist changes.
    """
    args = ctx.args
    entries = entries if ctx.dry_run else still_there(ctx.store, entries)
    if not entries:
        return entries
    if name and replace:
        unique = list({e.filename: e for e in entries}.values())
        ctx.store.save(name, unique, dry_run=ctx.dry_run)
        if not args.no_pin and not ctx.dry_run:
            pin_tracks(ctx.cfg.state_dir, name, [(e, "end") for e in unique])
    for target in [*([name] if name and not replace else []), *args.playlist]:
        insert_entries(
            ctx.store,
            target,
            entries,
            position="end" if target == name else position_for_new(ctx.cfg, args.at),
            dup_mode=dup_mode(args, default="skip"),
            pin=not args.no_pin,
            dry_run=ctx.dry_run,
        )
    return entries

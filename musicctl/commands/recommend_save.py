"""Downloading what `musicctl recommend` found, into playlists."""

from __future__ import annotations

from typing import Any

from ..core.manifest import pin_tracks
from ..core.models import PlaylistEntry
from ..ops.tracks import localize
from ..ops.transform import insert_entries
from ..services.suggestions import Recommendation
from ..smart.context import Candidate
from .args import dup_mode
from .base import Context


def save(
    ctx: Context, recs: list[Recommendation], name: str, replace: bool
) -> tuple[list[PlaylistEntry], list[dict[str, Any]]]:
    """
    Download `recs` into the playlist `name` ("": none) and those of `-p`.

    With `replace`, the new songs replace the old ones in one save, so that `undo` finds the old ones.

    Returns:
        The songs that are there, and those that were not downloaded. Without any, no playlist changes.
    """
    args = ctx.args
    tracks = [Candidate("", r.label, r.artist, r.title, 0, 0, url=r.url) for r in recs]
    entries, refused = localize(
        ctx.store,
        tracks,
        ctx.dry_run,
        ctx.progress(len(recs)),
        playlist=name or next(iter(args.playlist), ""),
    )
    if not entries:
        return entries, refused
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
            position="end" if target == name else args.at,
            dup_mode=dup_mode(args, default="skip"),
            pin=not args.no_pin,
            dry_run=ctx.dry_run,
        )
    return entries, refused

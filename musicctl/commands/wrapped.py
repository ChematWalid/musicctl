"""`musicctl wrapped`: your year in music."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from typing import Any

from ..core.lock import library_lock
from ..core.manifest import pin_tracks, set_pins
from ..errors import MusicctlError, UsageError
from ..services.wrapped import CHAPTERS, wrapped
from ..smart.context import EvalContext
from ..smart.engine import songs, to_entries
from ..sync.state import SyncedPlaylists
from ..ui.plural import count
from .args import add_no_refresh
from .base import CommandSpec, Context, register
from .wrapped_text import text_of

PLAYLIST = "Top Songs {year}"
SONGS = "songs"
"""The chapter that the playlist is made of."""


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `wrapped`."""
    p.add_argument("year", nargs="?", type=int, help="Which year (default: this one)")
    p.add_argument("--only", metavar="CHAPTERS", default="", help=f"Some of: {', '.join(CHAPTERS)}")
    p.add_argument(
        "--save",
        action="store_true",
        help="Make the playlist “Top Songs YEAR” of the most played songs; again: bring it up to date",
    )
    add_no_refresh(p)


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for a chapter that does not exist."""
    if unknown := [name for name in _only(args) if name not in CHAPTERS]:
        raise UsageError(f"Unknown chapter: {', '.join(unknown)} (known: {', '.join(CHAPTERS)})")


def _only(args: argparse.Namespace) -> list[str]:
    return [name.strip() for name in args.only.split(",") if name.strip()]


def _save(ctx: Context, data: EvalContext, review: dict[str, Any]) -> dict[str, Any]:
    """
    Put the songs of the review that the library has into their playlist, in place of those before.

    Songs that are not in it any more must not come back, so its pins are forgotten.
    """
    top: list[dict[str, Any]] = next(
        (it["data"]["top"] for it in review["chapters"] if it["id"] == SONGS), []
    )
    files = [row["file"] for row in top if row["file"]]
    if not files:
        raise MusicctlError(f"The library has none of the songs played in {review['year']}.")
    store, state_dir = ctx.store, ctx.cfg.state_dir
    name = store.resolve(PLAYLIST.format(year=review["year"]))
    entries = to_entries(store, songs(files, data))
    with nullcontext() if ctx.dry_run else library_lock(state_dir, timeout=ctx.args.lock_timeout):
        store.save(name, entries, dry_run=ctx.dry_run)
        if not ctx.dry_run:
            SyncedPlaylists(state_dir).forget(name)
            set_pins(state_dir, name, [])
            pin_tracks(state_dir, name, [(entry, "end") for entry in entries])
    return {
        "playlist": name,
        "songs": len(entries),
        "missing": len(top) - len(files),
        "refreshed": ctx.refresh([name]),
    }


def run(ctx: Context) -> int:
    """Execute `wrapped`. A server may have read the plays a minute ago, so they are read again."""
    check(ctx.args)
    only, bar = _only(ctx.args), ctx.steps()
    data = ctx.app.context(bar)
    data.forget_plays()
    made = [*only, SONGS] if only and ctx.args.save else only
    review = wrapped(data, ctx.args.year, made)
    bar.finish("Library read")
    data.save()
    saved = _save(ctx, data, review) if ctx.args.save else None
    review["chapters"] = [it for it in review["chapters"] if not only or it["id"] in only]
    text = text_of(review)
    if saved:
        ctx.out.result = f"{saved['playlist']}, {count(saved['songs'], 'song')}"
        missing = f" ({saved['missing']} more are not in the library)" if saved["missing"] else ""
        text += f"\n\nSaved as playlist '{saved['playlist']}': {count(saved['songs'], 'song')}{missing}."
    ctx.out.emit(review | {"saved": saved}, text)
    return 0


COMMAND = register(
    CommandSpec(
        "wrapped",
        "Your year in music: top songs and artists, discoveries, habits",
        configure,
        run,
        mutates=False,
        title=lambda args: "Save the top songs of the year" if args.save else "",
        check=check,
    )
)

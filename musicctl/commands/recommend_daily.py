"""`musicctl recommend --daily` and `musicctl recommend days`."""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import asdict
from datetime import datetime
from typing import Any

from ..core.daily_names import daily_name
from ..core.lock import library_lock
from ..errors import MusicctlError
from ..history.cliamp import CLIAMP
from ..ops.playlists import delete
from ..services import daily
from ..services.daily import DailyPlaylist
from ..services.recommend import SeedSpec, fetch_recommendations, resolve_seeds
from ..smart.context import default_history
from ..ui.plural import count
from .base import Context
from .recommend_save import save


def make_daily(ctx: Context) -> int:
    """Download today's playlist. With `--if-due`, do nothing when it is there."""
    args, store, now = ctx.args, ctx.store, datetime.now()
    if not ctx.dry_run:
        CLIAMP.keep(ctx.cfg)  # the timer may be all that runs each day
    if args.if_due and not daily.is_due(store, now):
        return _is_there(ctx, now)
    settings, name = daily.settings(ctx.cfg), daily_name(now.date())
    source = default_history(ctx.cfg)
    songs, reason = daily.choose_seeds(store, source)
    seeds = [{"kind": "song", "text": song} for song in songs]
    more = SeedSpec(args.from_playlists, args.seed, False, args.artist, args.genre, args.tag)
    if more != SeedSpec():
        seeds += resolve_seeds(store, more, source)
    skip = daily.recent_songs(ctx.cfg.state_dir, now)
    size = settings.daily_size if args.size is None else args.size
    recs = fetch_recommendations(ctx.cfg, seeds, size, args.include_known, skip)
    if not recs:
        raise MusicctlError("YouTube Music has no new songs for today.")
    with nullcontext() if ctx.dry_run else library_lock(ctx.cfg.state_dir, timeout=args.lock_timeout):
        if args.if_due and not daily.is_due(store, now):  # another run was faster
            return _is_there(ctx, now)
        entries, failed = save(ctx, recs, name, replace=True)
        if not entries:
            raise MusicctlError(f"None of the {count(len(recs), 'song')} could be downloaded.")
        if not ctx.dry_run:
            daily.remember(ctx.cfg, name, now.date(), (songs, reason), [rec.label for rec in recs])
            delete(ctx.app, daily.too_many(store, settings.daily_keep))
    refreshed = ctx.refresh([name, *args.playlist])
    ctx.out.emit(
        {
            "playlists": [name, *args.playlist],
            "downloaded": len(entries),
            "failed": failed,
            "refreshed": refreshed,
            "daily": _row(_today(ctx, now), now),
        },
        f"{name}: {count(len(entries), 'song')}, {failed} failed. {reason}.",
    )
    return 0


def _today(ctx: Context, now: datetime) -> DailyPlaylist | None:
    return next((d for d in daily.daily_playlists(ctx.store) if d.made_on == now.date()), None)


def _is_there(ctx: Context, now: datetime) -> int:
    today = _today(ctx, now)
    ctx.out.emit(
        {"playlists": [], "downloaded": 0, "failed": 0, "refreshed": {}, "daily": _row(today, now)},
        f"{daily_name(now.date())} is there already.",
    )
    return 0


def _row(found: DailyPlaylist | None, now: datetime) -> dict[str, Any] | None:
    if found is None:
        return None
    return asdict(found) | {"made_on": found.made_on.isoformat(), "today": found.made_on == now.date()}


def show_days(ctx: Context) -> int:
    """Print the daily playlists, whether today's is due, and how the last run went."""
    now, settings = datetime.now(), daily.settings(ctx.cfg)
    days, due = daily.daily_playlists(ctx.store), daily.is_due(ctx.store, now)
    run = daily.last_run(ctx.cfg.state_dir)
    lines = [f"{d.made_on:%a %d %b}  {d.name} ({count(d.tracks, 'song')})  {d.reason}".rstrip() for d in days]
    if due:
        lines.insert(0, "Today's is not made yet: `musicctl recommend --daily` downloads it.")
    ctx.out.emit(
        {
            "due": due,
            "mode": settings.daily,
            "size": settings.daily_size,
            "days": [_row(d, now) for d in days],
            "last_run": asdict(run) if run else None,
        },
        "\n".join(lines),
    )
    return 0

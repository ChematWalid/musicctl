"""`musicctl recommend --daily`, `recommend days` and `recommend keep`."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from typing import Any

from ..core.daily_names import WEEKDAYS, daily_name
from ..core.downloading import take_turn
from ..errors import MusicctlError, UsageError
from ..history.cliamp import CLIAMP
from ..ops import days
from ..ops.days import Gone
from ..ops.keep_day import find_day, keep_day
from ..ops.tracks import counted
from ..services import daily
from ..services.daily import DailyPlaylist
from ..services.daily_ahead import songs_go_on
from ..services.daily_cleanup import DELETE
from ..services.daily_from import choose
from ..services.daily_runs import Made, load
from ..services.recommend import fetch_recommendations
from ..services.seed_spec import SeedSpec
from ..services.seeds import Basis, resolve_seeds
from ..services.suggestions import Recommendation
from ..smart.context import default_history
from ..ui.planned import planned
from ..ui.plural import count
from .base import Context
from .recommend_save import download, save


def make_daily(ctx: Context) -> int:
    """
    Download today's playlist. With `--if-due`, do nothing when it is there.

    It has the turn from the last look whether it is, so that two of them do not make the same day.
    """
    args, store, now = ctx.args, ctx.store, datetime.now()
    if not ctx.dry_run:
        CLIAMP.keep(ctx.cfg)
    if args.if_due and not daily.is_due(store, now):
        return _is_there(ctx, now)
    settings, name = daily.settings(ctx.cfg), daily_name(now.date())
    basis, recs = _find_songs(ctx, settings, now)
    if not ctx.dry_run:
        take_turn()
    if args.if_due and not daily.is_due(store, now):
        return _is_there(ctx, now)
    there = days.look(store, name).files
    entries, refused = download(ctx, recs, name)
    with ctx.changing():
        before = replace(days.look(store, name), files=there)
        entries = save(ctx, entries, name, replace=True)
        if not entries:
            raise MusicctlError(f"None of the {count(len(recs), 'song')} could be downloaded.")
        made = Made(name, now.date(), basis.songs, basis.reason, tuple(rec.label for rec in recs))
        files = [entry.filename for entry in entries]
        gone = days.close(ctx.app, made, files, before, settings, ctx.dry_run)
        emptied = days.empty_old(ctx.cfg, settings, ctx.dry_run)
        refreshed = ctx.refresh([name, *args.playlist])
    payload = {
        "playlists": [name, *args.playlist],
        "downloaded": len(entries),
        **counted(refused),
        "refreshed": refreshed,
        "daily": _row(_today(ctx, now), now),
        "removed": [asdict(it) for it in gone if it.songs or it.stays],
        "emptied": emptied,
    }
    message = f"{name}: {count(len(entries), 'song')}{_missed(counted(refused)['failed'])}. {basis.reason}."
    _tell(ctx, payload, message, gone, emptied)
    return 0


def _find_songs(
    ctx: Context, settings: daily.DailySettings, now: datetime
) -> tuple[Basis, list[Recommendation]]:
    """What today is based on, and the songs. Raises `MusicctlError` without any."""
    args, store, source = ctx.args, ctx.store, default_history(ctx.cfg)
    basis = choose(store, settings.daily_from, source, daily.last_seeds(ctx.cfg.state_dir))
    seeds = basis.seeds
    more = SeedSpec(args.from_playlists, args.seed, False, args.artist, args.genre, args.tag)
    if more != SeedSpec():
        seeds = seeds + resolve_seeds(store, more, source)
    skip = daily.recent_songs(ctx.cfg.state_dir, now)
    size = settings.daily_size if args.size is None else args.size
    recs = fetch_recommendations(ctx.cfg, seeds, size, args.include_known, skip)
    if not recs:
        raise MusicctlError("YouTube Music has no new songs for today.")
    return basis, recs


def _tell(ctx: Context, payload: dict[str, Any], message: str, gone: list[Gone], emptied: list[str]) -> None:
    went = [it for it in gone if it.songs]
    if ctx.dry_run:
        plan = [change for it in went for change in planned(_to_trash(it), it.songs, deletes=True)]
        plan += planned(
            f"delete {count(len(emptied), 'song')} from the trash, for good", emptied, deletes=True
        )
        ctx.out.emit_plan(payload, plan, message)
        return
    ctx.out.removed = [{"playlist": it.playlist, "songs": it.songs, "batch": it.batch} for it in went]
    lines = [
        f"Went with {it.playlist}: {count(len(it.songs), 'song')}. `musicctl activity` names the way back"
        for it in went
    ]
    if emptied:
        lines.append(f"Deleted from the trash for good: {count(len(emptied), 'song')}")
    ctx.out.emit(payload, "\n".join([message, *lines]))


def _missed(songs: int) -> str:
    return f", {songs} could not be downloaded" if songs else ""


def _to_trash(gone: Gone) -> str:
    return f"move {count(len(gone.songs), 'song')} of {gone.playlist} to the trash"


def _today(ctx: Context, now: datetime) -> DailyPlaylist | None:
    return next((d for d in daily.daily_playlists(ctx.store) if d.made_on == now.date()), None)


def _is_there(ctx: Context, now: datetime) -> int:
    today, name = _today(ctx, now), daily_name(now.date())
    chosen = WEEKDAYS[now.weekday()] in daily.settings(ctx.cfg).daily_days
    ctx.out.emit(
        {
            "playlists": [],
            "downloaded": 0,
            "failed": 0,
            "not_downloaded": [],
            "refreshed": {},
            "daily": _row(today, now),
            "removed": [],
            "emptied": [],
        },
        f"{name} is there already." if today or chosen else f"There is no {name}: the day is not chosen.",
    )
    return 0


def _row(found: DailyPlaylist | None, now: datetime) -> dict[str, Any] | None:
    if found is None:
        return None
    return asdict(found) | {"made_on": found.made_on.isoformat(), "today": found.made_on == now.date()}


def include_earlier(ctx: Context) -> int:
    """`recommend days --include-earlier`: also those that are there now go with their songs."""
    if daily.settings(ctx.cfg).daily_after != DELETE:
        raise UsageError(
            "Songs only go with their day when the setting recommend.daily_after is delete.",
            action="edit_settings",
        )
    with ctx.changing():
        names, unknown = days.let_earlier_go(ctx.cfg.state_dir, ctx.store.exists, ctx.dry_run)
    lines = [f"Go like new ones: {', '.join(names) or 'none'}"]
    if unknown:
        lines.append(f"Their songs stay, since nobody noted what was downloaded: {', '.join(unknown)}")
    ctx.out.emit({"included": names, "unknown": unknown}, "\n".join(lines))
    return 0


def keep(ctx: Context) -> int:
    """`recommend keep [DAY] [--as NAME]`."""
    with ctx.changing():
        day = find_day(ctx.app, next(iter(ctx.args.urls), ""))
        new = keep_day(ctx.app, day, ctx.args.keep_as, ctx.dry_run)
    ctx.refresh([new])
    payload = {"from": day.name, "playlist": new, "tracks": day.tracks}
    message = f"{day.name} is the playlist '{new}' now ({count(day.tracks, 'song')}), and stays."
    if ctx.dry_run:
        ctx.out.emit_plan(payload, planned("rename 1 playlist, which then stays", [f"{day.name} -> {new}"]))
    else:
        ctx.out.emit(payload, message)
    return 0


def _line(day: DailyPlaylist, goes_on: date | None) -> str:
    goes = f"  (its songs go on {goes_on:%a %d %b})" if goes_on else ""
    return f"{day.made_on:%a %d %b}  {day.name} ({count(day.tracks, 'song')})  {day.reason}".rstrip() + goes


def show_days(ctx: Context) -> int:
    """Print the daily playlists and when their songs go, whether today's is due, and how the last run went."""
    now, settings, state_dir = datetime.now(), daily.settings(ctx.cfg), ctx.cfg.state_dir
    found, due = daily.daily_playlists(ctx.store), daily.is_due(ctx.store, now)
    run = daily.last_run(state_dir)
    first = now.date() if due else now.date() + timedelta(days=1)
    going = songs_go_on([d.name for d in found], load(state_dir), settings, first)
    lines = [_line(d, going.get(d.name)) for d in found]
    if due:
        lines.insert(0, "Today's is not made yet: `musicctl recommend --daily` downloads it.")
    ctx.out.emit(
        {
            "due": due,
            "mode": settings.daily,
            "size": settings.daily_size,
            "days": [_row(d, now) for d in found],
            "goes_on": {name: day.isoformat() for name, day in going.items()},
            "saved": daily.is_saved(state_dir, now.date()),
            "last_run": asdict(run) if run else None,
        },
        "\n".join(lines),
    )
    return 0

"""Library size, listening statistics, and optional deeper sections (`SECTIONS`)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection
from datetime import date, timedelta
from typing import Any

from ..core.merged import merged_files
from ..core.naming import AUDIO_EXTENSIONS
from ..history import DEFAULT
from ..history.stats import analyze, files_of_labels, played_files
from ..smart.context import EvalContext
from ..smart.tags import Tags

FORGOTTEN_MIN_PLAYS = 3
FORGOTTEN_DAYS = 180
TREND_MONTHS = 12
BITRATE_STEPS = (320, 256, 192, 128)


def gather_library_stats(
    ctx: EvalContext, top_n: int = 10, source: str = DEFAULT, sections: list[str] | None = None
) -> dict[str, Any]:
    """Track count, disk usage, playlist counts and listening stats, plus one key per section."""
    cfg, store = ctx.cfg, ctx.store
    track_files = (
        [p for p in cfg.tracks_dir.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS]
        if cfg.tracks_dir.is_dir()
        else []
    )
    total_bytes = sum(p.stat().st_size for p in track_files)
    playlists = [{"name": name, "tracks": len(store.load(name))} for name in store.names()]

    plays = ctx.history(source)
    hist = analyze(plays, top_n=top_n)
    top = [label for label, _count in hist.top_tracks]
    files = files_of_labels(top, plays, cfg.tracks_dir, merged_files(cfg))
    return {
        "tracks_dir": str(cfg.tracks_dir),
        "unique_tracks": len(track_files),
        "total_mib": round(total_bytes / (1024**2), 1),
        "playlists": playlists,
        "history_source": source,
        "total_plays": hist.total_plays,
        "top_tracks": [
            {"track": t, "plays": c, "file": file}
            for (t, c), file in zip(hist.top_tracks, files, strict=True)
        ],
        "top_artists": [{"artist": a, "plays": c} for a, c in hist.top_artists],
        **{name: SECTIONS[name](ctx, source, top_n) for name in sections or []},
    }


def forgotten(ctx: EvalContext, source: str, top_n: int) -> list[dict[str, Any]]:
    """Library tracks played often but not in the last six months, most played first."""
    before = ctx.now - timedelta(days=FORGOTTEN_DAYS)
    found = [
        (name, plays)
        for name, plays in ctx.file_plays(source, 0).items()
        if plays.count >= FORGOTTEN_MIN_PLAYS and plays.last_played < before
    ]
    found.sort(key=lambda item: (-item[1].count, item[1].last_played))
    return [
        {
            "label": name.rpartition(".")[0],
            "file": name,
            "plays": plays.count,
            "last_played": plays.last_played.isoformat(),
        }
        for name, plays in found[:top_n]
    ]


def _breakdown(ctx: EvalContext, source: str, key: str, value: Callable[[Tags], str]) -> list[dict[str, Any]]:
    """Tracks and plays per `value` of the tags ("" when the tag is missing)."""
    played = ctx.file_plays(source, 0)
    tracks: Counter[str] = Counter()
    plays: Counter[str] = Counter()
    for name, tags in ctx.tags.items():
        group = value(tags)
        tracks[group] += 1
        plays[group] += played[name].count if name in played else 0
    order = sorted(tracks, key=lambda group: (-tracks[group], -plays[group], group))
    return [{key: group, "tracks": tracks[group], "plays": plays[group]} for group in order]


def genres(ctx: EvalContext, source: str, top_n: int) -> list[dict[str, Any]]:
    """Tracks and plays per genre (a track counts for its first genre), biggest first."""
    return _breakdown(ctx, source, "genre", lambda t: t.genre)[:top_n]


def decades(ctx: EvalContext, source: str, top_n: int) -> list[dict[str, Any]]:
    """Tracks and plays per decade of release, oldest first; unknown years last."""
    rows = _breakdown(ctx, source, "decade", lambda t: f"{t.year // 10 * 10}s" if t.year else "")
    return sorted(rows, key=lambda row: (row["decade"] == "", row["decade"]))


def runs_of_days(days: Collection[date]) -> list[tuple[date, date]]:
    """The first and last of each run of consecutive `days`, oldest first."""
    runs: list[tuple[date, date]] = []
    for day in sorted(days):
        if runs and day - runs[-1][1] == timedelta(days=1):
            runs[-1] = (runs[-1][0], day)
        else:
            runs.append((day, day))
    return runs


def streaks(ctx: EvalContext, source: str, top_n: int) -> dict[str, Any]:
    """
    Runs of consecutive local days with at least one play.

    A run still lives when it ended yesterday: today may still get its play.
    """
    days = {p.played_at.astimezone().date() for p in ctx.history(source)}
    runs = runs_of_days(days)
    today = ctx.now.astimezone().date()

    def length(run: tuple[date, date]) -> int:
        return (run[1] - run[0]).days + 1

    longest = max(runs, key=length, default=None)
    alive = bool(runs) and runs[-1][1] >= today - timedelta(days=1)
    return {
        "active_days": len(days),
        "current": length(runs[-1]) if alive else 0,
        "longest": length(longest) if longest else 0,
        "longest_from": longest[0].isoformat() if longest else None,
        "longest_to": longest[1].isoformat() if longest else None,
    }


def trends(ctx: EvalContext, source: str, top_n: int) -> list[dict[str, Any]]:
    """Plays, favourite artist and favourite genre in each of the last 12 local months."""
    today = ctx.now.astimezone().date()
    last = today.year * 12 + today.month - 1
    plays = ctx.history(source)
    files = played_files(plays, ctx.cfg.tracks_dir, merged_files(ctx.cfg))
    by_month: dict[int, list[tuple[Any, str]]] = {m: [] for m in range(last - TREND_MONTHS + 1, last + 1)}
    for play, name in zip(plays, files, strict=True):
        day = play.played_at.astimezone()
        genre = ctx.tags.get(name, Tags()).genre if name else ""
        by_month.get(day.year * 12 + day.month - 1, []).append((play, genre))

    def favourite(counts: Counter[str]) -> str:
        return next((value for value, _ in counts.most_common(1)), "")

    return [
        {
            "month": f"{month // 12}-{month % 12 + 1:02d}",
            "plays": len(items),
            "top_artist": next((a for a, _ in analyze([p for p, _ in items], 1).top_artists), ""),
            "top_genre": favourite(Counter(g for _, g in items if g)),
        }
        for month, items in by_month.items()
    ]


def _bitrate_step(kbps: int) -> str:
    if not kbps:
        return "unknown"
    return next(
        (f"{step}k and more" for step in BITRATE_STEPS if kbps >= step), f"under {BITRATE_STEPS[-1]}k"
    )


def coverage(ctx: EvalContext, source: str, top_n: int) -> dict[str, Any]:
    """How much of the library has synced lyrics, genre, year and cover, and its formats and bitrates."""
    tags = ctx.tags
    total = len(tags)

    def share(count: int) -> dict[str, Any]:
        return {"tracks": count, "percent": round(100 * count / total, 1) if total else 0.0}

    by_format: dict[str, list[int]] = {}
    for name, t in tags.items():
        by_format.setdefault(name.rpartition(".")[2].lower(), []).append(t.bitrate)
    steps = Counter(_bitrate_step(t.bitrate) for t in tags.values())
    order = [*(_bitrate_step(step) for step in BITRATE_STEPS), _bitrate_step(1), _bitrate_step(0)]
    return {
        "tracks": total,
        "synced_lyrics": share(len(ctx.synced & tags.keys())),
        "lyrics": share(sum(1 for name in tags if ctx.lyrics.get(name))),
        "genre": share(sum(1 for t in tags.values() if t.genre)),
        "year": share(sum(1 for t in tags.values() if t.year)),
        "cover": share(sum(1 for t in tags.values() if t.cover)),
        "formats": [
            {"format": fmt, "average_kbps": round(sum(rates) / len(rates)), **share(len(rates))}
            for fmt, rates in sorted(by_format.items(), key=lambda item: -len(item[1]))
        ],
        "bitrates": [{"kbps": step, **share(steps[step])} for step in order if steps[step]],
    }


SECTIONS: dict[str, Callable[[EvalContext, str, int], Any]] = {
    "forgotten": forgotten,
    "genres": genres,
    "decades": decades,
    "trends": trends,
    "streaks": streaks,
    "coverage": coverage,
}
"""`stats <name>`: each takes the context, the history source and the length of top lists."""

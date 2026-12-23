"""`musicctl stats`: library size, listening statistics and deeper sections."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from ..errors import UsageError
from ..history import HISTORY
from ..services.stats import SECTIONS, gather_library_stats
from ..smart.context import EvalContext
from ..ui.plural import count
from .args import history_source
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `stats`."""
    p.add_argument(
        "sections",
        nargs="*",
        metavar="SECTION",
        help=f"Show these instead of the overview: {', '.join(SECTIONS)}, or all",
    )
    p.add_argument("--top", type=int, default=10, help="Length of top lists (default: 10)")
    p.add_argument(
        "--source",
        choices=HISTORY.names(),
        default=None,
        help="History provider (default: [history] source or cliamp)",
    )


def _overview(st: dict[str, Any]) -> list[str]:
    lines = [
        f"Songs folder:  {st['tracks_dir']} ({st['unique_tracks']} files, {st['total_mib']} MiB)",
        f"Playlists:     {len(st['playlists'])}",
        *(f"  - {p['name']}: {count(p['tracks'], 'song')}" for p in st["playlists"]),
        f"Plays ({st['history_source']}): {st['total_plays']} recorded",
    ]
    if st["top_artists"]:
        lines.append("Top artists:")
        lines += [f"  {a['plays']:3d}x  {a['artist']}" for a in st["top_artists"]]
    if st["top_tracks"]:
        lines.append("Top songs:")
        lines += [f"  {t['plays']:3d}x  {t['track']}" for t in st["top_tracks"]]
    return lines


def _forgotten(rows: list[dict[str, Any]]) -> list[str]:
    lines = [f"  {r['plays']:3d}x  {r['label']}  (last {r['last_played'][:10]})" for r in rows]
    return ["Forgotten favourites (not played for 6 months):", *(lines or ["  none"])]


def _groups(title: str, key: str, rows: list[dict[str, Any]]) -> list[str]:
    return [title, *(f"  {r['tracks']:5d} songs  {r['plays']:5d}x  {r[key] or '(unknown)'}" for r in rows)]


def _trends(rows: list[dict[str, Any]]) -> list[str]:
    most = max((r["plays"] for r in rows), default=0) or 1
    lines = []
    for r in rows:
        favourites = ", ".join(v for v in (r["top_artist"], r["top_genre"]) if v)
        lines.append(
            f"  {r['month']}  {r['plays']:5d}x  {'█' * round(20 * r['plays'] / most):<20}  {favourites}"
        )
    return ["Plays per month (favourite artist, genre):", *(line.rstrip() for line in lines)]


def _streaks(s: dict[str, Any]) -> list[str]:
    period = f" ({s['longest_from']} to {s['longest_to']})" if s["longest"] else ""
    return [
        "Listening streaks:",
        f"  Current: {count(s['current'], 'day')}",
        f"  Longest: {count(s['longest'], 'day')}{period}",
        f"  Days with music: {s['active_days']}",
    ]


def _coverage(c: dict[str, Any]) -> list[str]:
    parts = {"Synced lyrics": "synced_lyrics", "Any lyrics": "lyrics", "Genre": "genre", "Year": "year"}
    rows = [(label, c[key]) for label, key in {**parts, "Cover art": "cover"}.items()]
    rows += [(f"{f['format']} (average {f['average_kbps']}k)", f) for f in c["formats"]]
    rows += [(b["kbps"], b) for b in c["bitrates"]]
    return [
        f"Coverage of {count(c['tracks'], 'song')}:",
        *(f"  {label:<22} {v['percent']:5.1f}%  ({v['tracks']})" for label, v in rows),
    ]


_RENDER: dict[str, Callable[[Any], list[str]]] = {
    "forgotten": _forgotten,
    "genres": lambda rows: _groups("Genres:", "genre", rows),
    "decades": lambda rows: _groups("Decades:", "decade", rows),
    "trends": _trends,
    "streaks": _streaks,
    "coverage": _coverage,
}


def run(ctx: Context) -> int:
    """Execute `stats`."""
    wanted = list(dict.fromkeys(ctx.args.sections))
    unknown = [s for s in wanted if s not in (*SECTIONS, "all")]
    if unknown:
        raise UsageError(f"Unknown section: {', '.join(unknown)} (known: {', '.join(SECTIONS)}, all)")
    sections = list(SECTIONS) if "all" in wanted else wanted
    bar = ctx.steps()
    if sections:
        data = ctx.app.context(bar)
        data.forget_plays()  # a server may have read them a minute ago
    else:  # the overview does not need the tags, which may still have to be read
        data = EvalContext(ctx.cfg, ctx.store, progress=bar)
    st = gather_library_stats(data, ctx.args.top, history_source(ctx), sections)
    bar.finish("Library read")
    data.save()
    blocks = [_RENDER[name](st[name]) for name in sections]
    if not sections or "all" in wanted:
        blocks.insert(0, _overview(st))
    ctx.out.emit(st, "\n\n".join("\n".join(block) for block in blocks))
    return 0


COMMAND = register(
    CommandSpec("stats", "Show library size and listening statistics", configure, run, mutates=False)
)

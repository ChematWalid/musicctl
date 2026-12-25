"""
Evaluating smart rules.

Each filter is one small function registered with `@smart_filter`; to add a rule type,
add a field to `SmartRule` and one filter here.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import timedelta
from pathlib import Path

from ..core.models import PlaylistEntry
from ..core.naming import fold
from ..core.store import PlaylistStore
from ..errors import PlaylistNotFoundError
from ..history.stats import FilePlays
from .context import Candidate, EvalContext, default_history
from .rules import SmartRule
from .sorting import sort_tracks
from .tags import Tags

SmartFilter = Callable[[SmartRule, Candidate, EvalContext], bool]
FILTERS: list[SmartFilter] = []


def smart_filter(fn: SmartFilter) -> SmartFilter:
    """Register a filter; it is applied to every candidate of every rule."""
    FILTERS.append(fn)
    return fn


@smart_filter
def match_artist(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """Any of `artist` appears in the track's artist, in the tags or in the label."""
    haystack = fold(f"{c.artist} {c.label.partition(' - ')[0]}")
    return not rule.artist or any(fold(a) in haystack for a in rule.artist)


@smart_filter
def match_title(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """`title` regex matches the title, in the tags or in the label."""
    titles = (c.title, c.label.partition(" - ")[2] or c.label)
    return not rule.title or any(re.search(rule.title, title, re.IGNORECASE) for title in titles)


@smart_filter
def match_genre(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """Any of `genre` appears in the genre tag."""
    return not rule.genre or any(fold(g) in fold("\n".join(c.tags.genres)) for g in rule.genre)


@smart_filter
def match_year(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """Year tag within bounds (unknown years fail any bound)."""
    if not (rule.year_min or rule.year_max):
        return True
    return (
        bool(c.tags.year)
        and (c.tags.year >= rule.year_min)
        and (not rule.year_max or c.tags.year <= rule.year_max)
    )


@smart_filter
def match_duration(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """Length within bounds."""
    return c.duration >= rule.duration_min and (not rule.duration_max or c.duration <= rule.duration_max)


@smart_filter
def match_membership(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """In every `in_playlist`, in none of `not_in_playlist`."""
    return all(c.filename in ctx.members(p) for p in rule.in_playlist) and not any(
        c.filename in ctx.members(p) for p in rule.not_in_playlist
    )


@smart_filter
def match_plays(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """Play-count bounds and `never_played` (counts come from the rule's window)."""
    if rule.never_played and c.plays:
        return False
    return c.plays >= rule.played_min and (rule.played_max < 0 or c.plays <= rule.played_max)


@smart_filter
def match_added(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """File added within the last `added_within_days`."""
    return (
        not rule.added_within_days
        or c.added >= (ctx.now - timedelta(days=rule.added_within_days)).timestamp()
    )


@smart_filter
def match_where(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """The `where` expression matches."""
    return rule.filter(c, ctx)


def _pool(rule: SmartRule, ctx: EvalContext) -> list[tuple[str, str, int]]:
    """`(filename, label, duration)` for the rule's source playlists, or every song in Tracks/."""
    if rule.source:
        seen: dict[str, tuple[str, str, int]] = {}
        for playlist in rule.source:
            for e in ctx.store.load(ctx.store.resolve(playlist)):
                seen.setdefault(e.filename, (e.filename, e.label, e.duration))
        return list(seen.values())
    return [(name, os.path.splitext(name)[0], 0) for name in sorted(ctx.tags)]


def candidates(rule: SmartRule, ctx: EvalContext) -> list[Candidate]:
    """The songs that `rule` chooses from, with their tags, and with their plays if it needs them."""
    provider = rule.history or default_history(ctx.cfg)
    plays = ctx.file_plays(provider, rule.played_within_days) if rule.needs_history else {}
    return _candidates(_pool(rule, ctx), ctx, plays)


def songs(filenames: Iterable[str], ctx: EvalContext) -> list[Candidate]:
    """The songs with these file names, as `candidates` gives them for the library, in their order."""
    pool = [(name, os.path.splitext(name)[0], 0) for name in filenames if name in ctx.tags]
    return _candidates(pool, ctx, {})


def _candidates(
    pool: list[tuple[str, str, int]],
    ctx: EvalContext,
    plays: Mapping[str, FilePlays],
) -> list[Candidate]:
    out: list[Candidate] = []
    known = ctx.tags
    for filename, label, duration in pool:
        if filename not in known and not (ctx.cfg.tracks_dir / filename).is_file():
            continue
        tags = known.get(filename, Tags())
        artist, _sep, title = label.partition(" - ")
        fp = plays.get(filename)
        out.append(
            Candidate(
                filename=filename,
                label=label,
                artist=tags.artist or (artist if _sep else ""),
                title=tags.title or (title if _sep else label),
                duration=duration or tags.duration,
                added=tags.mtime or (ctx.cfg.tracks_dir / filename).stat().st_mtime,
                tags=tags,
                plays=fp.count if fp else 0,
                last_played=fp.last_played if fp else None,
            )
        )
    return out


def evaluate(rule: SmartRule, ctx: EvalContext) -> list[Candidate]:
    """
    Candidates passing every filter, sorted and limited per the rule.

    Raises:
        PlaylistNotFoundError: If the rule names a playlist that is gone. Taken for an empty one, it would let in
            the songs that the rule keeps out.
    """
    if gone := [name for name in rule.playlists if ctx.is_gone(name)]:
        raise PlaylistNotFoundError(f"Playlist not found: {', '.join(gone)}", action="edit_rules")
    with ctx.counting(rule.history):
        selected = [c for c in candidates(rule, ctx) if all(f(rule, c, ctx) for f in FILTERS)]
    sort_tracks(selected, rule.sort, rule.reverse)
    return selected[: rule.limit] if rule.limit > 0 else selected


def to_entries(store: PlaylistStore, selected: list[Candidate]) -> list[PlaylistEntry]:
    """Store entries for evaluated candidates."""
    root = store.cfg.tracks_dir
    return [
        PlaylistEntry(c.duration, c.label, store.entry_for_path(Path(root) / c.filename)) for c in selected
    ]

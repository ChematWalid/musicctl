"""
Evaluating smart rules.

Each filter is one small function registered with `@smart_filter`; to add a rule type,
add a field to `SmartRule` and one filter here.
"""

from __future__ import annotations

import copy
import logging
import os
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path

from ..core.config import MusicConfig
from ..core.merged import merged_files
from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..history import HISTORY
from ..history.base import Play
from ..history.stats import FilePlays, plays_by_file
from ..search import SearchIndex
from .rules import SmartRule
from .tags import TagCache, Tags

log = logging.getLogger("musicctl")


@dataclass
class Candidate:
    """A library file being considered for a smart playlist."""

    filename: str
    label: str
    artist: str
    title: str
    duration: int
    added: float
    tags: Tags = field(default_factory=Tags)
    plays: int = 0
    last_played: datetime | None = None
    url: str = ""


class EvalContext:
    """Shared, lazily computed data for evaluating several rules in one run."""

    def __init__(
        self,
        cfg: MusicConfig,
        store: PlaylistStore,
        now: datetime | None = None,
        progress: StepProgress = no_progress,
    ) -> None:
        self.cfg = cfg
        self.progress = progress
        self.store = store
        self.now = now or datetime.now(UTC)
        self._plays: dict[str, list[Play]] = {}
        self._membership: dict[str, set[str]] = {}
        self._window: dict[tuple[str, int], dict[str, FilePlays]] = {}

    @cached_property
    def tag_cache(self) -> TagCache:
        """Tag cache, created on first use."""
        return TagCache(self.cfg.state_dir)

    @cached_property
    def tags(self) -> dict[str, Tags]:
        """Tags of every library file."""
        return self.tag_cache.scan(self.cfg.tracks_dir, self.progress)

    def tags_of(self, c: Candidate) -> Tags:
        """Tags of one track (empty when it is not in the library)."""
        return self.tags.get(c.filename, c.tags) if c.filename else c.tags

    def plays_of(self, c: Candidate) -> FilePlays | None:
        """All recorded plays of one track in the default history (None when never played)."""
        return self.file_plays(default_history(self.cfg), 0).get(c.filename)

    @cached_property
    def index(self) -> SearchIndex:
        """The search index, brought up to date on first use."""
        index = SearchIndex(self.cfg.state_dir)
        index.update(self.cfg.tracks_dir, self.tags, self.progress)
        return index

    @cached_property
    def synced(self) -> set[str]:
        """Library files with line-timed lyrics (updates the search index)."""
        return self.index.synced()

    def history(self, provider: str) -> list[Play]:
        """Every play recorded by `provider`, oldest first (read once)."""
        if provider not in self._plays:
            self._plays[provider] = HISTORY.get(provider).plays(self.cfg)
        return self._plays[provider]

    @cached_property
    def lyrics(self) -> dict[str, str]:
        """Lyrics text per library file."""
        return self.index.lyrics()

    @cached_property
    def playlists(self) -> dict[str, list[str]]:
        """Filename -> names of the playlists containing it."""
        found: dict[str, list[str]] = {}
        for name in self.store.names():
            for filename in self.members(name):
                found.setdefault(filename, []).append(name)
        return found

    def playlists_of(self, c: Candidate) -> str:
        """Names of the playlists containing the track, one per line."""
        return "\n".join(self.playlists.get(c.filename, []))

    def members(self, playlist: str) -> set[str]:
        """Filenames in a playlist (resolved case-insensitively)."""
        name = self.store.resolve(playlist)
        if name not in self._membership:
            self._membership[name] = {e.filename for e in self.store.load(name)}
        return self._membership[name]

    def file_plays(self, provider: str, within_days: int) -> dict[str, FilePlays]:
        """Plays per library file from `provider`, limited to the last `within_days` (0 = all)."""
        key = (provider, within_days)
        if key not in self._window:
            since = self.now - timedelta(days=within_days) if within_days else None
            plays = [p for p in self.history(provider) if since is None or p.played_at >= since]
            self._window[key] = plays_by_file(plays, self.cfg.tracks_dir, merged_files(self.cfg))
        return self._window[key]

    def forget_plays(self) -> None:
        """Read the history again when it is next needed."""
        self._plays, self._window = {}, {}

    def view(self, progress: StepProgress) -> EvalContext:
        """A context for one more run at the present time, sharing everything loaded so far."""
        view = copy.copy(self)
        view.now, view.progress = datetime.now(UTC), progress
        return view

    def save(self) -> None:
        """Persist caches that changed."""
        if "tag_cache" in self.__dict__:
            self.tag_cache.save()


SmartFilter = Callable[[SmartRule, Candidate, EvalContext], bool]
FILTERS: list[SmartFilter] = []


def smart_filter(fn: SmartFilter) -> SmartFilter:
    """Register a filter; it is applied to every candidate of every rule."""
    FILTERS.append(fn)
    return fn


@smart_filter
def match_artist(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """Any of `artist` appears in the track's artist (or label)."""
    haystack = f"{c.artist} {c.label}".casefold()
    return not rule.artist or any(a.casefold() in haystack for a in rule.artist)


@smart_filter
def match_title(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """`title` regex matches the title."""
    return not rule.title or re.search(rule.title, c.title, re.IGNORECASE) is not None


@smart_filter
def match_genre(rule: SmartRule, c: Candidate, ctx: EvalContext) -> bool:
    """Any of `genre` appears in the genre tag."""
    return not rule.genre or any(g.casefold() in c.tags.genre.casefold() for g in rule.genre)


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
    return rule.filter.match(c, ctx)


SORTERS: dict[str, Callable[[Candidate], object]] = {
    "plays": lambda c: c.plays,
    "last_played": lambda c: c.last_played or datetime.min.replace(tzinfo=UTC),
    "added": lambda c: c.added,
    "artist": lambda c: c.label.casefold(),
    "title": lambda c: c.title.casefold(),
    "duration": lambda c: c.duration,
    "year": lambda c: c.tags.year,
}
DESCENDING_BY_DEFAULT = {"plays", "last_played", "added"}


def _pool(rule: SmartRule, ctx: EvalContext, known: dict[str, Tags]) -> list[tuple[str, str, int]]:
    """`(filename, label, duration)` for the rule's source playlists, or every file in Tracks/."""
    if rule.source:
        seen: dict[str, tuple[str, str, int]] = {}
        for playlist in rule.source:
            for e in ctx.store.load(ctx.store.resolve(playlist)):
                seen.setdefault(e.filename, (e.filename, e.label, e.duration))
        return list(seen.values())
    tracks = ctx.cfg.tracks_dir
    files = known or (
        [p.name for p in tracks.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS] if tracks.is_dir() else []
    )
    return [(name, os.path.splitext(name)[0], 0) for name in sorted(files)]


def default_history(cfg: MusicConfig) -> str:
    """`[history] source`, else cliamp."""
    return str(cfg.section("history").get("source", "cliamp"))


def candidates(rule: SmartRule, ctx: EvalContext, with_tags: bool = False) -> list[Candidate]:
    """Build candidates with exactly the data the rule needs (tags always, if `with_tags`)."""
    provider = rule.history or default_history(ctx.cfg)
    plays = ctx.file_plays(provider, rule.played_within_days) if rule.needs_history else {}
    known = ctx.tags if with_tags or rule.needs_tags else {}  # every file in Tracks/, with its mtime
    out: list[Candidate] = []
    for filename, label, duration in _pool(rule, ctx, known):
        path = ctx.cfg.tracks_dir / filename
        if filename not in known and not path.is_file():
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
                added=tags.mtime or path.stat().st_mtime,
                tags=tags,
                plays=fp.count if fp else 0,
                last_played=fp.last_played if fp else None,
            )
        )
    return out


def sort_tracks(tracks: list[Candidate], key: str, reverse: bool = False) -> None:
    """Sort in place by a `SORTERS` key, `random`, or (no key) only reverse when asked."""
    if key == "random":
        random.shuffle(tracks)
    elif key in SORTERS:
        descending = (key in DESCENDING_BY_DEFAULT) != reverse
        tracks.sort(key=SORTERS[key], reverse=descending)  # type: ignore[arg-type]
    elif reverse:
        tracks.reverse()


def evaluate(rule: SmartRule, ctx: EvalContext) -> list[Candidate]:
    """Candidates passing every filter, sorted and limited per the rule."""
    selected = [c for c in candidates(rule, ctx) if all(f(rule, c, ctx) for f in FILTERS)]
    sort_tracks(selected, rule.sort, rule.reverse)
    return selected[: rule.limit] if rule.limit > 0 else selected


def to_entries(store: PlaylistStore, selected: list[Candidate]) -> list[PlaylistEntry]:
    """Store entries for evaluated candidates."""
    root = store.cfg.tracks_dir
    return [
        PlaylistEntry(c.duration, c.label, store.entry_for_path(Path(root) / c.filename)) for c in selected
    ]

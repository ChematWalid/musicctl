"""
The one search: songs, artists, albums and playlists by their words, also mistyped ones.

`musicctl search`, the pipeline stage and the window all ask here, and nobody else ranks.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, get_args

from ..core.naming import fold
from ..core.spelling import corrections
from ..search import best_line, marks
from ..smart.context import Candidate, EvalContext
from ..smart.engine import songs
from .collections import same
from .names import Named

Keeps = Callable[[Candidate], bool]
Kind = Literal["artists", "songs", "playlists", "albums", "lyrics"]
KINDS: tuple[Kind, ...] = get_args(Kind)
"""Of two that fit equally well, the earlier one is better; what is only in the lyrics always comes last."""
TITLE_HAS_WORDS = 2
"""See `_fit`."""
LOOKED_AT = 200
"""Songs among which one that is called exactly so is put first."""


@dataclass(frozen=True)
class SongHit:
    """
    A song that was found.

    Attributes:
        sung: Some of the words are only in its lyrics.
        line: The lyric line with the words, "" when there is none.
        marks: Where the words are in `line`: first character, and the one after the last.
    """

    song: Candidate
    sung: bool
    line: str
    marks: list[tuple[int, int]]


@dataclass(frozen=True)
class Songs:
    """
    The best songs, and how many there are in all: `tagged` ones, and those found by their lyrics.

    `fit` is how well the title of the best one fits, see `_fit`.
    """

    hits: list[SongHit]
    tagged: int
    sung: int
    fit: int

    def __bool__(self) -> bool:
        return bool(self.hits)


@dataclass(frozen=True)
class Group:
    """The best results of one kind, and how many there are in all."""

    kind: Kind
    total: int
    items: Sequence[SongHit | Named]


@dataclass(frozen=True)
class Results[T]:
    """What was found, and the words that were searched for instead of the given ones ("": those)."""

    found: T
    corrected: str = ""


def _forgiving[T](ctx: EvalContext, query: str, search: Callable[[str], T]) -> Results[T]:
    """`search(query)`; only when that finds nothing, the first correction that finds something."""
    found = search(query)
    if found:
        return Results(found)
    for meant in corrections(query, ctx.words):
        if found := search(meant):
            return Results(found, meant)
    return Results(found)


def find_songs(ctx: EvalContext, query: str, limit: int, keeps: Keeps | None = None) -> Results[Songs]:
    """
    The songs with the words of `query` in their tags or lyrics, the best `limit` first.

    Only those that `keeps` accepts, if it is given.
    """
    return _forgiving(ctx, query, lambda words: _songs(ctx, words, keeps, limit, 0))


def find_all(ctx: EvalContext, query: str, limit: int, keeps: Keeps | None = None) -> Results[list[Group]]:
    """
    The best `limit` results of each kind, grouped; with `keeps` only songs, as in `find_songs`.

    The group with the best result of all is the first, and that result the first in it.
    """
    return _forgiving(ctx, query, lambda words: _groups(ctx, words, limit, keeps))


def _groups(ctx: EvalContext, query: str, limit: int, keeps: Keeps | None) -> list[Group]:
    songs = _songs(ctx, query, keeps, limit, limit)
    found = [
        (songs.fit, Group("songs", songs.tagged, [hit for hit in songs.hits if not hit.sung])),
        (len(KINDS), Group("lyrics", songs.sung, [hit for hit in songs.hits if hit.sung])),
    ]
    if keeps is None:
        found.append(_named("artists", ctx.names.artists, query, limit))
        found.append(_named("albums", ctx.names.albums, query, limit))
        found.append(_named("playlists", ctx.names.playlists, query, limit))
    ranked = sorted(found, key=lambda it: (it[0], KINDS.index(it[1].kind)))
    return [group for _fit, group in ranked if group.total]


def _fit(text: str, wanted: str, more: str = "") -> int | None:
    """
    How well a name fits, 0 is best: it is what is wanted, begins with it, has words that begin with the
    wanted words (also some of `more`), or has those anywhere. None if it does not fit.
    """
    if text == wanted:
        return 0
    if text.startswith(wanted):
        return 1
    parts, whole = wanted.split(), f"{text} {more}"
    if not all(part in whole for part in parts):
        return None
    words = whole.split()
    if all(any(word.startswith(part) for word in words) for part in parts):
        return 2
    return 3 if all(part in text for part in parts) else None


def _plain(query: str) -> str:
    """`query` as names are compared, without quotes and other signs."""
    return " ".join(re.findall(r"\w+", same(query)))


def _named(kind: Kind, names: Sequence[Named], query: str, limit: int) -> tuple[int, Group]:
    wanted = _plain(query)
    fits = [
        (fit, it) for it in names if wanted and (fit := _fit(it.text, wanted, fold(it.artist))) is not None
    ]
    fits.sort(key=lambda found: (found[0], -found[1].tracks, found[1].text))
    best = fits[0][0] if fits else len(KINDS)
    return best, Group(kind, len(fits), [it for _fit, it in fits[:limit]])


def _songs(ctx: EvalContext, query: str, keeps: Keeps | None, limit: int, sung: int) -> Songs:
    """
    The best `limit` songs; at least the best `sung` of those found by their lyrics are among them.

    The index knows how much the words weigh, but not that a title is nothing else.
    """
    found, wanted, words = ctx.index.find(query), _plain(query), re.findall(r"\w+", fold(query))
    tagged, others = found.tagged, found.sung
    if keeps:
        tagged = [song.filename for song in songs(tagged, ctx) if keeps(song)]
        others = [song.filename for song in songs(others, ctx) if keeps(song)]
    looked_at = songs(tagged[: max(limit, LOOKED_AT)], ctx)
    fits = [_title_fit(song, wanted) for song in looked_at]
    order = sorted(range(len(looked_at)), key=lambda i: (fits[i], i))[:limit]
    chosen = [(looked_at[i], False) for i in order]
    chosen += [(song, True) for song in songs(others[: max(sung, limit - len(chosen))], ctx)]
    hits = []
    for song, is_sung in chosen:
        line = best_line(ctx.lyrics.get(song.filename, ""), words)
        hits.append(SongHit(song, is_sung, line, marks(line, words)))
    return Songs(hits, len(tagged), len(others), min(fits, default=TITLE_HAS_WORDS))


def _title_fit(song: Candidate, wanted: str) -> int:
    """How well the title fits; a song whose artist or album has the words is as good as one with other words."""
    fit = _fit(same(song.title), wanted)
    return TITLE_HAS_WORDS if fit is None else min(fit, TITLE_HAS_WORDS)


def in_playlist(ctx: EvalContext, playlist: str) -> Keeps:
    """Leaves the songs of `playlist`. Raises `PlaylistNotFoundError` if there is none."""
    ctx.store.load_required(ctx.store.resolve(playlist))
    members = ctx.members(playlist)
    return lambda song: song.filename in members

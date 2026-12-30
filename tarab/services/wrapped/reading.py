"""From the play history to the plays of one year."""

from __future__ import annotations

from collections.abc import Sequence

from ...core.merged import merged_files
from ...core.naming import normalize_key
from ...history import Play
from ...history.everything import with_times
from ...history.stats import played_files
from ...smart.context import EvalContext, default_history
from ...smart.tags import Tags
from ..collections import same
from .base import Listen, Review, Song


class _Songs:
    """The song of each play, looked up once for all plays of it."""

    def __init__(self, tags: dict[str, Tags]) -> None:
        self.tags = tags
        self.names: dict[str, str] = {}
        self._in_library: set[str] = set()
        self._known: dict[tuple[str, str, str, str | None], Song] = {}

    def of(self, play: Play, file: str | None) -> Song:
        key = (play.artist, play.title, play.album, file)
        if key not in self._known:
            self._known[key] = self._song(play, file)
        return self._known[key]

    def _song(self, play: Play, file: str | None) -> Song:
        tags = self.tags.get(file, Tags()) if file else Tags()
        artist, title = tags.artist or play.artist, tags.title or play.title
        names = tags.artists or tuple(filter(None, (name.strip() for name in artist.split(","))))
        first = names[0] if names else ""
        return Song(
            file or f"{normalize_key(first)}/{normalize_key(title) or title}",
            artist,
            title,
            file,
            self._keys(names, in_library=file is not None),
            tags.album or play.album,
            tags.album_artist or first,
            tags.genre,
            tags.year,
        )

    def _keys(self, names: Sequence[str], in_library: bool) -> tuple[str, ...]:
        """The keys of `names`, which are remembered; as the library writes them, if it does."""
        keys = {same(name) or name: name for name in names}
        for key, name in keys.items():
            if key not in self.names or (in_library and key not in self._in_library):
                self.names[key] = name
        if in_library:
            self._in_library.update(keys)
        return tuple(keys)


def _listens(ctx: EvalContext) -> tuple[list[Listen], dict[str, str]]:
    """
    Every play until now, oldest first, and the names of the artists.

    A play in the future was noted by a wrong clock.
    """
    plays = [p for p in with_times(ctx.history(default_history(ctx.cfg)), ctx.now) if p.title]
    files = played_files(plays, ctx.cfg.tracks_dir, merged_files(ctx.cfg))
    songs = _Songs(ctx.tags)
    listens = []
    for play, file in zip(plays, files, strict=True):
        if play.played_at > ctx.now:
            continue
        at = play.played_at.astimezone()
        song = songs.of(play, file)
        listens.append(Listen(at, at.date(), song, play.heard, play.estimated, play.player, play.source))
    return listens, songs.names


def read(ctx: EvalContext, year: int | None) -> tuple[Review, list[int]]:
    """The review of `year` (None: this one), still without chapters, and the years that have plays."""
    listens, names = _listens(ctx)
    now = ctx.now.astimezone()
    year = now.year if year is None else year
    review = Review(
        year,
        now,
        [x for x in listens if x.at.year == year],
        [x for x in listens if x.at.year < year],
        names,
        ctx,
    )
    return review, sorted({x.at.year for x in listens})

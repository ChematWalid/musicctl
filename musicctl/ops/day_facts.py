"""What is known about the songs of a day: who has them, and whether they were listened to."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cached_property

from ..core.liked import liked_files
from ..core.merged import merged_files
from ..core.store import PlaylistStore
from ..errors import MusicctlError
from ..history.base import DEFAULT
from ..history.cliamp import CLIAMP
from ..services.daily_cleanup import Song
from ..services.daily_runs import Leaving
from ..services.queue import files_in_players
from ..smart.context import EvalContext
from ..sync.orphans import used_files

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class Plays:
    """The files that were ever listened to, and the days on which anything was."""

    files: frozenset[str]
    days: frozenset[date]


def _small(names: Iterable[str]) -> frozenset[str]:
    return frozenset(name.casefold() for name in names)


def _known[T](what: str, find: Callable[[], T]) -> T | None:
    """What `find` gives (None: it cannot tell)."""
    try:
        return find()
    except (MusicctlError, OSError, ValueError) as exc:
        log.warning("The songs of the day stay, since it is not known %s: %s", what, exc)
        return None


def plays_of(store: PlaylistStore) -> Plays:
    """Every play that counts. Raises `MusicctlError` when some cannot be read."""
    CLIAMP.listed()
    context = EvalContext(store.cfg, store)
    days = frozenset(play.played_at.astimezone().date() for play in context.history(DEFAULT))
    return Plays(_small(context.file_plays(DEFAULT, 0)), days)


class Facts:
    """Each thing is found once, for all days. `lists` are the playlists as they will be."""

    def __init__(self, store: PlaylistStore, lists: Mapping[str, set[str] | None]) -> None:
        self.store, self.lists = store, lists

    @cached_property
    def _merged(self) -> frozenset[str] | None:
        return _known("which songs were merged", lambda: _small(merged_files(self.store.cfg).values()))

    @cached_property
    def _used(self) -> frozenset[str] | None:
        return _known("what the playlists have", lambda: _small(used_files(self.store, self.lists)))

    @cached_property
    def _liked(self) -> frozenset[str] | None:
        return _known("which songs you like", lambda: _small(liked_files(self.store)))

    @cached_property
    def _plays(self) -> Plays | None:
        return _known("what you listened to", lambda: plays_of(self.store))

    @cached_property
    def _waiting(self) -> frozenset[str] | None:
        return _known("what is in the player", lambda: _small(files_in_players(self.store.cfg)))

    def of(self, day: Leaving) -> list[Song]:
        """
        What is known about the files of `day` that are still there.

        Without any play while the day was there, nobody counted, and a song without one may have been heard.
        """
        plays = self._plays
        counted = plays is None or any(day.made_on <= it <= day.until for it in plays.days)

        def song(file: str) -> Song:
            name = file.casefold()
            new = _has(self._merged, name)
            played = _has(plays.files if plays else None, name)
            return Song(
                file,
                downloaded=None if new is None else not new,
                elsewhere=_has(self._used, name),
                liked=_has(self._liked, name),
                played=played or (False if counted and played is not None else None),
                in_player=_has(self._waiting, name),
                counted=counted,
            )

        return [song(file) for file in day.files if (self.store.cfg.tracks_dir / file).is_file()]


def _has(names: frozenset[str] | None, name: str) -> bool | None:
    return None if names is None else name in names

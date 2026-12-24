"""The tracks that rules and queries are about, and what is known of them: tags, plays, playlists, lyrics."""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cached_property
from typing import TYPE_CHECKING

from ..core.config import MusicConfig
from ..core.liked import liked_files, liked_name
from ..core.merged import merged_files
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..history import DEFAULT, HISTORY
from ..history.base import Play
from ..history.stats import FilePlays, count_plays, played_files
from ..search import SearchIndex
from .rules import filled_by_rules, same_name
from .tags import TagCache, Tags

if TYPE_CHECKING:
    from ..services.names import Names


def default_history(cfg: MusicConfig) -> str:
    """`[history] source`, else every play on this computer."""
    return str(cfg.section("history").get("source", DEFAULT))


@dataclass
class Candidate:
    """
    A library file being considered for a smart playlist, or a song that is not there yet.

    Attributes:
        url: Where to get it.
        picture: Address of the cover of its album.
    """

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
    picture: str = ""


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
        self.provider = default_history(cfg)
        self._plays: dict[str, list[Play]] = {}
        self._files: dict[str, list[str | None]] = {}
        self._membership: dict[str, set[str]] = {}
        self._window: dict[tuple[str, int], dict[str, FilePlays]] = {}
        self._viewed: EvalContext | None = None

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
        """All plays of one track in the history that counts now (None when never played)."""
        return self.file_plays(self.provider, 0).get(c.filename)

    @contextmanager
    def counting(self, provider: str) -> Iterator[None]:
        """Let the plays of the history `provider` count inside the block ("": no other one than before)."""
        before, self.provider = self.provider, provider or self.provider
        try:
            yield
        finally:
            self.provider = before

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
    def liked(self) -> frozenset[str]:
        """Filenames of the liked songs."""
        return liked_files(self.store)

    @cached_property
    def names(self) -> Names:
        """
        The artists, albums and playlists (found at the first search, once for every view).

        `services.names` is imported late, since it needs the songs that are defined here.
        """
        if self._viewed:
            return self._viewed.names
        from ..services.names import names_of

        return names_of(self)

    @cached_property
    def words(self) -> dict[str, int]:
        """Every word that a search can find, with how often it is there (for the first typing mistake)."""
        if self._viewed:
            return self._viewed.words
        words = Counter(self.index.words())
        words.update(word for playlist in self.names.playlists for word in re.findall(r"\w+", playlist.text))
        return words

    @cached_property
    def playlists(self) -> dict[str, list[str]]:
        """Filename -> names of the playlists containing it."""
        found: dict[str, list[str]] = {}
        for name in self.store.names():
            for filename in self._files_in(name):
                found.setdefault(filename, []).append(name)
        return found

    def playlists_of(self, c: Candidate) -> str:
        """Names of the playlists containing the track, one per line."""
        return "\n".join(self.playlists.get(c.filename, []))

    def members(self, playlist: str) -> set[str]:
        """Filenames in a playlist (resolved case-insensitively)."""
        return self._files_in(self.store.resolve(playlist))

    def _files_in(self, name: str) -> set[str]:
        """The same for a name as it is: to resolve one lists all playlists."""
        if name not in self._membership:
            self._membership[name] = {e.filename for e in self.store.load(name)}
        return self._membership[name]

    def is_gone(self, playlist: str) -> bool:
        """Whether there is no such playlist. The liked songs and those of a rule may only not be there yet."""
        name = self.store.resolve(playlist)
        later = {same_name(liked_name(self.store)), *filled_by_rules(self.cfg)}
        return not (self.store.exists(name) or name in self._membership or same_name(name) in later)

    def filled(self, playlist: str, filenames: Collection[str]) -> None:
        """`playlist` has these songs now, or would have them after a dry run."""
        self._membership[self.store.resolve(playlist)] = set(filenames)
        self.__dict__.pop("playlists", None)

    def file_plays(self, provider: str, within_days: int) -> dict[str, FilePlays]:
        """Plays per library file from `provider`, limited to the last `within_days` (0 = all)."""
        key = (provider, within_days)
        if key not in self._window:
            since = self.now - timedelta(days=within_days) if within_days else None
            files = self._files_of(provider)
            recent = [
                i for i, p in enumerate(self.history(provider)) if since is None or p.played_at >= since
            ]
            plays = self.history(provider)
            self._window[key] = count_plays((plays[i] for i in recent), (files[i] for i in recent))
        return self._window[key]

    def _files_of(self, provider: str) -> list[str | None]:
        """The library file of each play (found once)."""
        if provider not in self._files:
            plays = self.history(provider)
            self._files[provider] = played_files(plays, self.cfg.tracks_dir, merged_files(self.cfg))
        return self._files[provider]

    def fill_plays(self, tracks: list[Candidate]) -> None:
        """Set the plays of `tracks`."""
        for t in tracks:
            played = self.plays_of(t)
            t.plays, t.last_played = (played.count, played.last_played) if played else (0, None)

    def keep_plays_of(self, earlier: EvalContext) -> None:
        """Take over what `earlier` read of the history, and which files that is about if there are no others now."""
        self._plays = earlier._plays
        if self.tags.keys() == earlier.tags.keys():
            self._files, self._window = earlier._files, earlier._window

    def forget_plays(self) -> None:
        """Read the history again when it is next needed."""
        self._plays, self._files, self._window = {}, {}, {}

    def view(self, progress: StepProgress) -> EvalContext:
        """A context for one more run at the present time, sharing everything loaded so far."""
        view = copy.copy(self)
        view.now, view.progress, view._viewed = datetime.now(UTC), progress, self._viewed or self
        return view

    def save(self) -> None:
        """Persist caches that changed."""
        if "tag_cache" in self.__dict__:
            self.tag_cache.save()

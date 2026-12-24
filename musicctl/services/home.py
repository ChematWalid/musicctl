"""
What to put on now: the sections of the start page, from what is on this computer.

To add a section, write a function and decorate it with `@SECTIONS.add("name")` (plugins: entry-point group
`musicctl.home`). It gets a `Home` and returns a `Section`, or None when there is nothing to show. Nothing here
may wait for the network.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from functools import cached_property
from typing import Any, Literal

from ..app import App
from ..core.merged import merged_files
from ..core.playlist_info import PlaylistInfo
from ..core.progress import StepProgress, no_progress
from ..download.local import TrackIndex
from ..errors import MusicctlError
from ..history import DEFAULT, HISTORY
from ..ops.listing import playlists_with_info
from ..registry import Registry
from ..smart.context import Candidate, default_history
from ..smart.engine import candidates
from ..smart.rules import SmartRule
from . import daily, last_played, suggestions
from .place import Source
from .seeds import because
from .stats import forgotten
from .taste import taste

log = logging.getLogger("musicctl")

MOST_SECTIONS = 7
MOST_ITEMS = 12
RECENT_DAYS = 30
ON_REPEAT_PLAYS = 2

Kind = Literal["continue", "days", "recommendations", "songs", "albums", "playlists"]


@dataclass(frozen=True)
class Resume:
    """Where the last list goes on.

    Attributes:
        title: What the list is called.
        source: Where it comes from (None: that is gone, or was never known).
        label / file: Of the song.
        seconds: Into the song.
        position: Of the song in the list, from 1.
        left: Songs that are still to come, with this one.
    """

    title: str
    source: dict[str, Any] | None
    label: str
    file: str
    seconds: float
    position: int
    tracks: int
    left: int


type Item = Candidate | PlaylistInfo | dict[str, Any]


@dataclass(frozen=True)
class Section:
    """One row of the page.

    Attributes:
        kind: What the items are, and so how they are shown. `songs` are `Candidate`s, `days` and `playlists`
            `PlaylistInfo`s; the others are rows of JSON: a `Resume`, an album, what was recommended.
        reason: Why this is here, for people.
        made: When it was found, if that matters (seconds since 1970).
        asks: The user has to allow it first: there are no items yet.
    """

    id: str
    title: str
    kind: Kind
    items: Sequence[Item]
    reason: str = ""
    made: float | None = None
    asks: bool = False


class Home:
    """What the sections have in common, each read once and only if one needs it."""

    def __init__(self, app: App, progress: StepProgress = no_progress) -> None:
        self.app, self.cfg, self.store = app, app.cfg, app.store
        self.ctx = app.context(progress)

    @cached_property
    def history(self) -> str:
        """The play history to use: one that has to be downloaded would hold everything up."""
        name = default_history(self.cfg)
        return name if HISTORY.get(name).local else DEFAULT

    @cached_property
    def songs(self) -> list[Candidate]:
        """The library with all plays."""
        played = self.ctx.file_plays(self.history, 0)
        songs = candidates(SmartRule(""), self.ctx, with_tags=True)
        for song in songs:
            if plays := played.get(song.filename):
                song.plays, song.last_played = plays.count, plays.last_played
        return songs

    @cached_property
    def playlists(self) -> list[PlaylistInfo]:
        """All of them, with their plays."""
        return playlists_with_info(self.app, self.ctx.file_plays(self.history, 0))

    @property
    def can_start(self) -> bool:
        """Whether songs can be recommended: there is something to start from."""
        return bool(self.songs or taste(self.cfg).seeds())

    @property
    def recent(self) -> float:
        """What is later than this is new, in seconds since 1970."""
        return (self.ctx.now - timedelta(days=RECENT_DAYS)).timestamp()


SECTIONS: Registry[Callable[[Home], Section | None]] = Registry("home section", "musicctl.home")
"""In the order of the page."""


def sections(home: Home) -> list[Section]:
    """What there is to show now. A section that cannot be read is a warning: the others are there."""
    found = []
    for name, section in SECTIONS.items():
        try:
            shown = section(home)
        except (MusicctlError, OSError, ValueError) as exc:
            log.warning("Home is without “%s”: %s", name, exc)
            continue
        if shown is not None:
            found.append(shown)
    return found[:MOST_SECTIONS]


def _some[T: Item](
    ident: str, title: str, kind: Kind, items: Sequence[T], reason: str = "", made: float | None = None
) -> Section | None:
    return Section(ident, title, kind, items[:MOST_ITEMS], reason, made) if items else None


def _title(source: Source | None) -> str:
    if source is None or source.kind in ("query", "smart"):
        return (source.name if source else "") or "What you played last"
    return "Library" if source.kind == "library" else source.name


@SECTIONS.add("continue")
def _continue(home: Home) -> Section | None:
    """The songs of a list may still be there when its playlist is gone."""
    place = last_played.resumable(home.cfg.state_dir)
    if place is None:
        return None
    source = place.source
    if source and source.kind == "playlist" and not home.store.exists(source.name):
        source = None
    song, tracks = place.current, len(place.songs)
    resume = Resume(
        _title(place.source),
        asdict(source) if source else None,
        song.label,
        song.file,
        place.seconds,
        place.position,
        tracks,
        tracks - place.position + 1,
    )
    return Section("continue", "Continue", "continue", [asdict(resume)])


@SECTIONS.add("days")
def _days(home: Home) -> Section | None:
    """Also without any, while today's could be made."""
    made = daily.daily_playlists(home.store)
    known = {playlist.name: playlist for playlist in home.playlists}
    items = [known[day.name] for day in made if day.name in known]
    if not items and (not home.can_start or daily.settings(home.cfg).daily == "off"):
        return None
    return Section("days", "Made for you", "days", items, made[0].reason if made else "")


@SECTIONS.add("recommended")
def _recommended(home: Home) -> Section | None:
    """Needs something to start from. A song found by something else than what the user likes or plays tells no reason."""
    allowed, state_dir = suggestions.allowed(home.cfg), home.cfg.state_dir
    title = "Recommended songs"
    if allowed is False or not home.can_start:
        return None
    if allowed is None:
        return Section("recommended", title, "recommendations", [], asks=True)
    library = TrackIndex((song.filename for song in home.songs), merged_files(home.cfg))
    rows = [suggestions.row(home.cfg, song, library) for song in suggestions.last(state_dir)]
    items = [row for row in rows if row["file"] is None][:MOST_ITEMS]
    seeds, likes = [row["seed"] for row in items], {seed["text"] for seed in taste(home.cfg).seeds()}
    reason = because([it for it in seeds if it in likes], [it for it in seeds if " - " in it])
    return Section("recommended", title, "recommendations", items, reason, suggestions.made(state_dir))


@SECTIONS.add("on_repeat")
def _on_repeat(home: Home) -> Section | None:
    recent = home.ctx.file_plays(home.history, RECENT_DAYS)
    times = {name: plays.count for name, plays in recent.items() if plays.count >= ON_REPEAT_PLAYS}
    songs = sorted((s for s in home.songs if s.filename in times), key=lambda s: -times[s.filename])
    return _some(
        "on_repeat", "On repeat", "songs", songs, f"What you played most in the last {RECENT_DAYS} days"
    )


@SECTIONS.add("forgotten")
def _forgotten(home: Home) -> Section | None:
    by_file = {song.filename: song for song in home.songs}
    rows = forgotten(home.ctx, home.history, MOST_ITEMS)
    songs = [by_file[row["file"]] for row in rows if row["file"] in by_file]
    return _some(
        "forgotten", "Long not heard", "songs", songs, "You played these often, but not for half a year"
    )


@SECTIONS.add("new")
def _new(home: Home) -> Section | None:
    songs = sorted((s for s in home.songs if s.added >= home.recent), key=lambda s: -s.added)
    return _some("new", "New in your library", "songs", songs, f"Added in the last {RECENT_DAYS} days")


@SECTIONS.add("playlists")
def _playlists(home: Home) -> Section | None:
    """Those played last, then the others by their last change."""
    mine = [playlist for playlist in home.playlists if playlist.kind != "daily" and playlist.tracks]
    mine.sort(key=lambda it: (it.last_played or 0, it.updated), reverse=True)
    return _some("playlists", "Your playlists", "playlists", mine)


def songs_of(home: Home, ident: str) -> tuple[str, list[Candidate]]:
    """
    The title and the songs of one section, to play them.

    Raises:
        UnknownNameError: If there is no such section.
        MusicctlError: If it has no songs of the library now.
    """
    section = SECTIONS.get(ident)(home)
    songs = [item for item in section.items if isinstance(item, Candidate)] if section else []
    if section is None or not songs:
        raise MusicctlError(f"There are no songs in the section {ident!r} of Home now.")
    return section.title, songs


def greeting(now: datetime) -> str:
    """What fits the hour of `now`."""
    if 5 <= now.hour < 12:
        return "Good morning"
    return "Good afternoon" if 12 <= now.hour < 18 else "Good evening"

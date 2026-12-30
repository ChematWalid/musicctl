"""
Artists and albums: who is credited for a song, which songs belong together, and numbers about them.

Names are the same if they differ only in case, accents or spaces. An album belongs to its album artist, so
that a compilation stays together and two albums with one title stay apart.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from ..core.naming import fold, sort_text
from ..errors import UsageError
from ..smart.context import Candidate, EvalContext
from ..smart.sorting import sort_known

MOST_PLAYED = 5
NO_YEAR = 9999
"""Sorts after all others."""


@dataclass(frozen=True)
class Numbers:
    """What an artist and an album both have.

    Attributes:
        last_played: Seconds since 1970 (None: never).
        file: The song whose cover stands for all.
    """

    name: str
    tracks: int
    duration: int
    plays: int
    last_played: float | None
    added: float
    file: str


@dataclass(frozen=True)
class Album(Numbers):
    """An album. `artist` is the album artist, "" when nobody is named; `year` is the latest of its songs."""

    artist: str
    year: int | None


@dataclass(frozen=True)
class Artist(Numbers):
    """An artist, with the number of albums they are on."""

    albums: int


@dataclass(frozen=True)
class ArtistPage:
    """All about one artist.

    Attributes:
        songs: By album, the oldest first; those without an album last.
        most_played: The first few of them, the most played on top.
        playlists: Those with a song of the artist.
    """

    artist: Artist
    songs: list[Candidate]
    albums: list[Album]
    most_played: list[Candidate]
    playlists: list[str]


@dataclass(frozen=True)
class AlbumPage:
    """All about one album; `songs` in the order of the record."""

    album: Album
    songs: list[Candidate]
    playlists: list[str]


def same(name: str) -> str:
    """What two spellings of one name have in common."""
    return " ".join(fold(name).split())


def artists_of(song: Candidate) -> tuple[str, ...]:
    """Each artist whom the tags name; a text such as "A & B" is one, as bands are called so."""
    return song.tags.artists or ((song.artist,) if song.artist else ())


def album_artist_of(song: Candidate) -> str:
    """The artist of the whole album, else the first one of the song."""
    return song.tags.album_artist or next(iter(artists_of(song)), "")


def is_by(song: Candidate, artist: str) -> bool:
    """
    Whether `artist` is credited for the song or its album.

    A part of "A, B" counts too: statistics count plays for each of them, whatever a comma means in a name.
    """
    names = (song.artist, *artists_of(song), song.tags.album_artist, *song.artist.split(","))
    return bool(same(artist)) and same(artist) in map(same, names)


def is_on(song: Candidate, album: str, artist: str = "") -> bool:
    """Whether the song is on `album` (of `artist`, if one is given)."""
    if not same(album) or same(song.tags.album) != same(album):
        return False
    return not artist or same(album_artist_of(song)) == same(artist)


def by_record(song: Candidate) -> tuple[Any, ...]:
    """Sorts the songs of one album."""
    return song.tags.disc, song.tags.track, sort_text(song.title)


def _by_album(song: Candidate) -> tuple[Any, ...]:
    tags = song.tags
    return not tags.album, tags.year or NO_YEAR, sort_text(tags.album), *by_record(song)


def _usual(names: Iterable[str]) -> str:
    """The most common spelling."""
    return Counter(names).most_common(1)[0][0]


def _numbers(name: str, songs: Sequence[Candidate]) -> dict[str, Any]:
    played = [s.last_played.timestamp() for s in songs if s.last_played]
    with_cover = next((s for s in songs if s.tags.cover), songs[0])
    return {
        "name": name,
        "tracks": len(songs),
        "duration": sum(s.duration for s in songs),
        "plays": sum(s.plays for s in songs),
        "last_played": max(played, default=None),
        "added": max(s.added for s in songs),
        "file": with_cover.filename,
    }


def _group[K: Hashable](
    songs: Iterable[Candidate], keys: Callable[[Candidate], Iterable[K]]
) -> dict[K, list[Candidate]]:
    """The songs of each key; a song may have several."""
    groups: dict[K, list[Candidate]] = {}
    for song in songs:
        for key in dict.fromkeys(keys(song)):
            groups.setdefault(key, []).append(song)
    return groups


def _album(songs: Sequence[Candidate]) -> Album:
    songs = sorted(songs, key=by_record)
    return Album(
        **_numbers(_usual(s.tags.album for s in songs), songs),
        artist=_usual(album_artist_of(s) for s in songs),
        year=max(s.tags.year for s in songs) or None,
    )


def albums(songs: Iterable[Candidate]) -> list[Album]:
    """The albums of `songs`; songs without one are left out."""
    with_album = (s for s in songs if same(s.tags.album))
    groups = _group(with_album, lambda s: [(same(s.tags.album), same(album_artist_of(s)))])
    return [_album(group) for group in groups.values()]


def _artist(name: str, songs: Sequence[Candidate]) -> Artist:
    return Artist(**_numbers(name, songs), albums=len(albums(songs)))


def artists(songs: Iterable[Candidate]) -> list[Artist]:
    """Each artist who is credited for one of `songs`."""
    groups = _group(songs, lambda s: filter(None, map(same, artists_of(s))))
    return [
        _artist(_usual(name for s in group for name in artists_of(s) if same(name) == key), group)
        for key, group in groups.items()
    ]


ORDERS: dict[str, Callable[[Any], Any]] = {
    "name": lambda it: sort_text(it.name),
    "tracks": lambda it: it.tracks,
    "duration": lambda it: it.duration,
    "plays": lambda it: it.plays,
    "last_played": lambda it: it.last_played,
    "added": lambda it: it.added,
}
"""What artists and albums can be sorted by."""
ALBUM_ORDERS = ORDERS | {"artist": lambda it: sort_text(it.artist), "year": lambda it: it.year}


def sort_by[N: Numbers](found: list[N], key: str, reverse: bool = False) -> list[N]:
    """`found` in one of the `ORDERS`; equal ones by name, and those without a value last."""
    value = ALBUM_ORDERS[key]
    named = sorted(found, key=ORDERS["name"])
    return sort_known(named, value, lambda it: value(it) in (None, ""), key, reverse)


def _playlists(songs: Iterable[Candidate], ctx: EvalContext) -> list[str]:
    found = {name for song in songs for name in ctx.playlists.get(song.filename, [])}
    return [name for name in ctx.store.names() if name in found]


def artist_songs(library: Iterable[Candidate], name: str) -> list[Candidate]:
    """The songs of an artist, album by album. Raises `UsageError` if there are none."""
    songs = sorted((s for s in library if is_by(s, name)), key=_by_album)
    if not songs:
        raise UsageError(f"The library has no song by {name!r}.")
    return songs


def album_songs(library: Iterable[Candidate], name: str, artist: str = "") -> list[Candidate]:
    """
    The songs of an album, in the order of the record.

    Raises:
        UsageError: If there is no such album, or several and no `artist` that tells which.
    """
    songs = sorted((s for s in library if is_on(s, name, artist)), key=by_record)
    if not songs:
        raise UsageError(f"The library has no album {name!r}" + (f" by {artist!r}." if artist else "."))
    found = albums(songs)
    if len(found) > 1:
        names = ", ".join(repr(album.artist) for album in sort_by(found, "artist"))
        raise UsageError(f"Several albums are called {name!r}: add --artist with one of {names}.")
    return songs


def artist_page(library: Iterable[Candidate], name: str, ctx: EvalContext) -> ArtistPage:
    """All about an artist, for songs whose plays are known. Raises `UsageError` if there are no songs."""
    songs = artist_songs(library, name)
    spelled = [known for s in songs for known in (*artists_of(s), s.tags.album_artist, s.artist)]
    usual = _usual([known for known in spelled if same(known) == same(name)] or [name])
    most = sorted((s for s in songs if s.plays), key=lambda s: -s.plays)[:MOST_PLAYED]
    return ArtistPage(
        _artist(usual, songs),
        songs,
        sort_by(albums(songs), "year", reverse=True),
        most,
        _playlists(songs, ctx),
    )


def album_page(library: Iterable[Candidate], name: str, artist: str, ctx: EvalContext) -> AlbumPage:
    """All about an album, see `album_songs`."""
    songs = album_songs(library, name, artist)
    return AlbumPage(_album(songs), songs, _playlists(songs, ctx))

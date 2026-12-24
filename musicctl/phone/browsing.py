"""Artists, albums and songs, as apps read them page by page."""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable

from ..core.naming import sort_text
from ..services.collections import Album, same, sort_by
from ..smart.context import Candidate
from .answers import Data
from .asked import Asked
from .catalogue import Catalogue
from .ids import album_of
from .params import Params
from .refusal import MISSING, Refusal
from .shapes import album_shape, artist_shape, song_shape, songs_shape

FOLDER = {"id": 1, "name": "Music"}
"""There is one library; apps want at least one."""
OTHER_LETTERS = "#"
PAGE = 10
MOST = 500
"""The limits of the Subsonic API for a page."""
LAST_YEAR = 9999


def folders(_asked: Asked) -> Data:
    """`getMusicFolders`"""
    return {"musicFolders": {"musicFolder": [FOLDER]}}


def genres(asked: Asked) -> Data:
    """`getGenres`"""
    catalogue = asked.library.now()
    songs: dict[str, list[Candidate]] = {}
    for song in catalogue.songs.values():
        if song.tags.genre:
            songs.setdefault(song.tags.genre, []).append(song)
    found = [
        {"value": name, "songCount": len(own), "albumCount": len({same(s.tags.album) for s in own} - {""})}
        for name, own in sorted(songs.items())
    ]
    return {"genres": {"genre": found}}


def _letter(name: str) -> str:
    first = sort_text(name)[:1].upper()
    return first if first.isalpha() else OTHER_LETTERS


def artists(asked: Asked) -> Data:
    """`getArtists`: by the first letter, without a leading "The"."""
    letters: dict[str, list[Data]] = {}
    for artist in sort_by(list(asked.library.now().artists.values()), "name"):
        letters.setdefault(_letter(artist.name), []).append(artist_shape(artist))
    index = [{"name": letter, "artist": found} for letter, found in sorted(letters.items())]
    return {"artists": {"ignoredArticles": "The", "index": index}}


def artist(asked: Asked) -> Data:
    """`getArtist`"""
    catalogue = asked.library.now()
    found, albums = catalogue.artist(asked.params.need("id"))
    newest = sort_by(list(albums.values()), "year", reverse=True)
    return {"artist": artist_shape(found) | {"album": [album_shape(a, catalogue) for a in newest]}}


def album(asked: Asked) -> Data:
    """`getAlbum`"""
    catalogue = asked.library.now()
    found, songs = catalogue.album(asked.params.need("id"))
    return {"album": album_shape(found, catalogue) | {"song": songs_shape(songs, catalogue)}}


def song(asked: Asked) -> Data:
    """`getSong`"""
    catalogue = asked.library.now()
    return {"song": song_shape(catalogue.song(asked.params.need("id")), catalogue)}


def _shuffled(catalogue: Catalogue, _params: Params) -> list[Album]:
    return random.sample(list(catalogue.albums.values()), len(catalogue.albums))


def _none(_catalogue: Catalogue, _params: Params) -> list[Album]:
    return []


def _by(key: str, reverse: bool = False, played: bool = False) -> Callable[[Catalogue, Params], list[Album]]:
    """Sorted by `key`; `played`: only those that were played."""

    def ordered(catalogue: Catalogue, _params: Params) -> list[Album]:
        found = [album for album in catalogue.albums.values() if album.plays or not played]
        return sort_by(found, key, reverse)

    return ordered


def _by_year(catalogue: Catalogue, params: Params) -> list[Album]:
    """The newest first when `fromYear` is the later one."""
    first, last = params.number("fromYear", 0, LAST_YEAR), params.number("toYear", LAST_YEAR, LAST_YEAR)
    low, high = sorted((first, last))
    found = [album for album in catalogue.albums.values() if album.year and low <= album.year <= high]
    return sort_by(found, "year", reverse=first > last)


def _of_genre(catalogue: Catalogue, params: Params) -> list[Album]:
    wanted = same(params.need("genre"))
    on = {album_of(song) for song in catalogue.songs.values() if same(song.tags.genre) == wanted}
    return sort_by([album for key, album in catalogue.albums.items() if key in on], "name")


ORDERS: dict[str, Callable[[Catalogue, Params], list[Album]]] = {
    "random": _shuffled,
    "newest": _by("added", reverse=True),
    "frequent": _by("plays", reverse=True, played=True),
    "recent": _by("last_played", reverse=True, played=True),
    "alphabeticalByName": _by("name"),
    "alphabeticalByArtist": _by("artist"),
    "byYear": _by_year,
    "byGenre": _of_genre,
    "highest": _none,
    "starred": _none,
}
"""The kinds of `getAlbumList2`. musicctl knows no ratings and no liked albums."""


def album_list(asked: Asked) -> Data:
    """`getAlbumList2`"""
    order = ORDERS.get(asked.params.need("type"))
    if order is None:
        raise Refusal(MISSING, "There is no such type of list.")
    catalogue = asked.library.now()
    size, offset = asked.params.page("size", "offset", PAGE, MOST)
    found = order(catalogue, asked.params)[offset : offset + size]
    return {"albumList2": {"album": [album_shape(album, catalogue) for album in found]}}


def _songs_of_genre(catalogue: Catalogue, genre: str) -> Iterable[Candidate]:
    return (s for s in catalogue.songs.values() if not genre or same(s.tags.genre) == same(genre))


def random_songs(asked: Asked) -> Data:
    """`getRandomSongs`"""
    params, catalogue = asked.params, asked.library.now()
    low, high = params.number("fromYear", 0, LAST_YEAR), params.number("toYear", LAST_YEAR, LAST_YEAR)
    pool = [s for s in _songs_of_genre(catalogue, params.get("genre")) if low <= s.tags.year <= high]
    chosen = random.sample(pool, min(params.number("size", PAGE, MOST), len(pool)))
    return {"randomSongs": {"song": songs_shape(chosen, catalogue)}}


def songs_by_genre(asked: Asked) -> Data:
    """`getSongsByGenre`"""
    catalogue = asked.library.now()
    count, offset = asked.params.page("count", "offset", PAGE, MOST)
    found = sorted(_songs_of_genre(catalogue, asked.params.need("genre")), key=lambda s: sort_text(s.label))
    return {"songsByGenre": {"song": songs_shape(found[offset : offset + count], catalogue)}}

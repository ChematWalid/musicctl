"""`search3`: artists, albums and songs. Apps also read the whole library with it, by asking for nothing."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..core.naming import sort_text
from ..services.collections import Album, Artist, same, sort_by
from ..smart.context import Candidate
from .answers import Data
from .asked import Asked
from .catalogue import Catalogue
from .shapes import album_shape, artist_shape, songs_shape

PAGE = 20
MOST = 5000
NOTHING = "\"' "
"""Some apps send two quotes when they ask for everything."""


def _named[T: (Album, Artist)](found: Mapping[str, T], words: list[str]) -> list[T]:
    """Those with every one of `words` in their name, or in that of the artist of the album."""
    texts = (
        (it, same(f"{it.name} {it.artist}" if isinstance(it, Album) else it.name)) for it in found.values()
    )
    return sort_by([it for it, text in texts if all(word in text for word in words)], "name")


def _songs(catalogue: Catalogue, query: str) -> list[Candidate]:
    """The best first; everything by name, so that no page has a song of another one."""
    if not query:
        return sorted(catalogue.songs.values(), key=lambda s: (sort_text(s.label), s.filename))
    found = catalogue.find(query)
    return catalogue.of_files([*found.tagged, *found.sung])


def search(asked: Asked) -> Data:
    """`search3`"""
    catalogue, params = asked.library.now(), asked.params
    query = params.get("query").strip(NOTHING)
    words = same(query).split()

    def page[T](kind: str, found: list[T]) -> list[T]:
        count, offset = params.page(f"{kind}Count", f"{kind}Offset", PAGE, MOST)
        return found[offset : offset + count]

    result: dict[str, Any] = {
        "artist": [artist_shape(a) for a in page("artist", _named(catalogue.artists, words))],
        "album": [album_shape(a, catalogue) for a in page("album", _named(catalogue.albums, words))],
        "song": songs_shape(page("song", _songs(catalogue, query)), catalogue),
    }
    return {"searchResult3": result}

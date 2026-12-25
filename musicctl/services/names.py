"""The names in a library that are no songs: artists, albums and playlists, to be found by them."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..smart.context import EvalContext
from ..smart.engine import songs
from .collections import albums, artists, same


def plain(name: str) -> str:
    """`name` as a search compares it, without quotes and other signs, unless it is nothing else."""
    return " ".join(re.findall(r"\w+", same(name))) or same(name)


@dataclass(frozen=True)
class Named:
    """
    An artist, an album or a playlist.

    Attributes:
        text: The name as it is compared.
        file: The song whose cover stands for it.
        artist: Of an album ("" when nobody is named), as `year`.
    """

    name: str
    text: str
    file: str
    tracks: int
    artist: str = ""
    year: int | None = None


@dataclass(frozen=True)
class Names:
    """All of them, each once however it is spelled."""

    artists: list[Named]
    albums: list[Named]
    playlists: list[Named]


def names_of(ctx: EvalContext) -> Names:
    """The names in the library of `ctx`."""
    library = songs(ctx.tags, ctx)
    playlists = []
    for name in ctx.store.names():
        entries = ctx.store.load(name)
        playlists.append(Named(name, plain(name), entries[0].filename if entries else "", len(entries)))
    return Names(
        [Named(it.name, plain(it.name), it.file, it.tracks) for it in artists(library)],
        [Named(it.name, plain(it.name), it.file, it.tracks, it.artist, it.year) for it in albums(library)],
        playlists,
    )

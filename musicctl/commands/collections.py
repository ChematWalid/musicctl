"""`musicctl artists`, `albums`, `artist NAME` and `album NAME`: the library by who made it."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import asdict
from typing import Any

from ..query.base import Run
from ..query.sources import library
from ..query.text import track_table
from ..services import collections
from ..services.collections import ALBUM_ORDERS, ORDERS, Album, Artist, Numbers
from ..smart.context import Candidate
from ..ui.plural import count
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def _length(seconds: int) -> str:
    hours, minutes = seconds // 3600, seconds // 60 % 60
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _line(it: Numbers) -> str:
    name = f"{it.artist} - {it.name}" if isinstance(it, Album) and it.artist else it.name
    year = f" ({it.year})" if isinstance(it, Album) and it.year else ""
    return f"{name}{year}: {count(it.tracks, 'song')}, {_length(it.duration)}, {count(it.plays, 'play')}"


def _songs(ctx: Context) -> tuple[list[Candidate], Run]:
    """The library with its plays."""
    state = Run(ctx.app, progress=ctx.steps())
    songs = library(state)
    state.ctx.fill_plays(songs)
    state.close()
    return songs, state


def _configure_list(orders: Sequence[str]) -> Callable[[argparse.ArgumentParser], None]:
    def configure(p: argparse.ArgumentParser) -> None:
        names = ", ".join(sorted(orders))
        p.add_argument(
            "--sort",
            choices=sorted(orders),
            default="name",
            metavar="KEY",
            help=f"By {names} (default: name)",
        )
        p.add_argument(
            "--reverse", action="store_true", help="The other way round; what is not known stays last"
        )

    return configure


def _show_list(ctx: Context, found: Sequence[Artist] | Sequence[Album], songs: int, what: str) -> int:
    if songs and not found:
        log.info("No song has an %s in its tags.", what)
    elif not found:
        log.info("There is no music yet.", extra={"action": "add_songs"})
    rows = collections.sort_by(list(found), ctx.args.sort, ctx.args.reverse)
    ctx.out.emit([asdict(it) for it in rows], "\n".join(map(_line, rows)))
    return 0


def run_artists(ctx: Context) -> int:
    """Execute `artists`."""
    songs, _state = _songs(ctx)
    return _show_list(ctx, collections.artists(songs), len(songs), "artist")


def run_albums(ctx: Context) -> int:
    """Execute `albums`."""
    songs, _state = _songs(ctx)
    return _show_list(ctx, collections.albums(songs), len(songs), "album")


def _page(
    it: Numbers, songs: list[Candidate], playlists: list[str], liked: Collection[str]
) -> tuple[dict[str, Any], list[str]]:
    rows, text = track_table(songs, liked, with_plays=True)
    lines = [_line(it), *([f"In playlists: {', '.join(playlists)}"] if playlists else []), "", text]
    return asdict(it) | {"playlists": playlists, "songs": rows}, lines


def _name(p: argparse.ArgumentParser) -> None:
    p.add_argument("name", nargs="+", metavar="NAME", help="Without case and accents")


def run_artist(ctx: Context) -> int:
    """Execute `artist`."""
    songs, state = _songs(ctx)
    page = collections.artist_page(songs, " ".join(ctx.args.name), state.ctx)
    data, lines = _page(page.artist, page.songs, page.playlists, state.ctx.liked)
    data |= {
        "albums": [asdict(album) for album in page.albums],
        "most_played": track_table(page.most_played, state.ctx.liked, with_plays=True)[0],
    }
    albums = [f"  {_line(album)}" for album in page.albums]
    ctx.out.emit(data, "\n".join([lines[0], *(["Albums:", *albums] if albums else []), *lines[1:]]))
    return 0


def _configure_album(p: argparse.ArgumentParser) -> None:
    _name(p)
    p.add_argument("--artist", default="", help="The artist of the album, where several have its name")


def run_album(ctx: Context) -> int:
    """Execute `album`."""
    songs, state = _songs(ctx)
    page = collections.album_page(songs, " ".join(ctx.args.name), ctx.args.artist, state.ctx)
    data, lines = _page(page.album, page.songs, page.playlists, state.ctx.liked)
    ctx.out.emit(data, "\n".join(lines))
    return 0


for _spec in (
    CommandSpec("artists", "List all artists", _configure_list([*ORDERS]), run_artists, mutates=False),
    CommandSpec("albums", "List all albums", _configure_list([*ALBUM_ORDERS]), run_albums, mutates=False),
    CommandSpec("artist", "Show the albums and songs of an artist", _name, run_artist, mutates=False),
    CommandSpec("album", "Show the songs of an album", _configure_album, run_album, mutates=False),
):
    register(_spec)

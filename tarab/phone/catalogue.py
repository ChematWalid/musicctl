"""The library as apps see it: songs, albums, artists and playlists, each found by its id."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from ..app import App
from ..core.fsutil import leads_to
from ..core.naming import AUDIO_EXTENSIONS
from ..core.playlist_info import PlaylistInfo
from ..ops.listing import playlists_with_info
from ..search import Found
from ..services.collections import Album, Artist, albums, artists, artists_of, by_record, same
from ..smart.context import Candidate, EvalContext
from ..smart.engine import songs
from .ids import album_id, album_of, artist_id, cover_id, playlist_id, song_id
from .refusal import NOT_FOUND, Refusal


@dataclass(frozen=True)
class Playlist:
    """A playlist, with those of its songs that are there."""

    info: PlaylistInfo
    songs: tuple[Candidate, ...]


@dataclass(frozen=True)
class Catalogue:
    """
    One state of the library, by id. It never changes: a newer one takes its place.

    Attributes:
        sizes: The bytes of each file, by its name.
        liked: The names of the liked files.
        find: The search of the library.
    """

    songs: Mapping[str, Candidate]
    playlists: Mapping[str, Playlist]
    sizes: Mapping[str, int]
    liked: frozenset[str]
    find: Callable[[str], Found]

    @cached_property
    def albums(self) -> dict[str, Album]:
        """All of them; songs without an album are on none."""
        return {album_id(album.name, album.artist): album for album in albums(self.songs.values())}

    @cached_property
    def artists(self) -> dict[str, Artist]:
        """Each one who is named for a song."""
        return {artist_id(artist.name): artist for artist in artists(self.songs.values())}

    @cached_property
    def on_album(self) -> dict[str | None, list[Candidate]]:
        """The songs of each album in the order of the record: apps ask for every album, one by one."""
        found: dict[str | None, list[Candidate]] = {}
        for song in sorted(self.songs.values(), key=by_record):
            found.setdefault(album_of(song), []).append(song)
        return found

    def song(self, ident: str) -> Candidate:
        """Raises `Refusal` if there is none with this id, as the others do."""
        return _known(self.songs, ident)

    def playlist(self, ident: str) -> Playlist:
        return _known(self.playlists, ident)

    def album(self, ident: str) -> tuple[Album, list[Candidate]]:
        """An album, with its songs in the order of the record."""
        return _known(self.albums, ident), self.on_album[ident]

    def artist(self, ident: str) -> tuple[Artist, dict[str, Album]]:
        """An artist, with the albums that they are on."""
        artist = _known(self.artists, ident)
        name = same(artist.name)
        return artist, {
            key: album
            for key, album in self.albums.items()
            if any(name in map(same, artists_of(song)) for song in self.on_album[key])
        }

    def _pictured(self, ident: str) -> Playlist | None:
        """The playlist with this id, or the first whose own cover has it."""
        own = (p for p in self.playlists.values() if p.info.cover and cover_id(Path(p.info.cover)) == ident)
        return self.playlists.get(ident) or next(own, None)

    def own_cover(self, ident: str) -> Path | None:
        """The picture that was chosen for the playlist with this id, as long as it is there."""
        playlist = self._pictured(ident)
        path = Path(playlist.info.cover) if playlist and playlist.info.cover else None
        return path if path and path.is_file() else None

    def picture_of(self, ident: str) -> str:
        """The file whose cover stands for the song, album, artist or playlist with this id. Raises `Refusal`."""
        if ident in self.songs:
            return self.songs[ident].filename
        if playlist := self._pictured(ident):
            return next(iter(playlist.info.front), "")
        return _known({**self.albums, **self.artists}, ident).file

    def of_files(self, names: Iterable[str]) -> list[Candidate]:
        """The songs with these file names that are there, in their order."""
        found = (self.songs.get(song_id(name)) for name in names)
        return [song for song in found if song is not None]


def _known[T](found: Mapping[str, T], ident: str) -> T:
    if ident not in found:
        raise Refusal(NOT_FOUND, "The library does not have this.")
    return found[ident]


def _sizes(folder: Path) -> dict[str, int]:
    """Of each file of the library; a link to something else than a song is none."""
    if not folder.is_dir():
        return {}
    with os.scandir(folder) as entries:
        return {
            entry.name: entry.stat().st_size
            for entry in entries
            if entry.is_file() and (not entry.is_symlink() or leads_to(Path(entry), AUDIO_EXTENSIONS))
        }


def read_catalogue(app: App, ctx: EvalContext) -> Catalogue:
    """The library of `app` as it is now, with the plays of each song. All in it can be played on the phone."""
    sizes = _sizes(app.cfg.tracks_dir)
    library = songs((name for name in ctx.tags if name in sizes), ctx)
    ctx.fill_plays(library)
    by_name = {song.filename: song for song in library}
    playlists = {}
    for info in playlists_with_info(app):
        there = (by_name.get(entry.filename) for entry in app.store.load(info.name))
        playlists[playlist_id(info.name)] = Playlist(info, tuple(song for song in there if song))
    return Catalogue(
        songs={song_id(name): song for name, song in by_name.items()},
        playlists=playlists,
        sizes=sizes,
        liked=ctx.liked,
        find=ctx.index.find,
    )

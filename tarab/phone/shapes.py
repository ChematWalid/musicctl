"""Songs, albums, artists and playlists in the words of the Subsonic API."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path, PurePath
from typing import Any

from ..services.collections import Album, Artist
from ..smart.context import Candidate
from .catalogue import Catalogue, Playlist
from .ids import album_id, album_of, artist_id, artist_of, cover_id, playlist_id, song_id

PICTURES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
KINDS = {
    ".mp3": "audio/mpeg",
    ".opus": "audio/ogg",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
}
"""Not from `mimetypes`: what that knows depends on the computer."""


def when(seconds: float) -> str:
    """A time as apps read it."""
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def kind_of(filename: str) -> str:
    """What the file is, for the app and for HTTP."""
    return (KINDS | PICTURES).get(PurePath(filename).suffix.lower(), "application/octet-stream")


def song_shape(song: Candidate, catalogue: Catalogue) -> dict[str, Any]:
    """One song. When it was liked is not known, so a liked one has the day on which it came."""
    tags, ident = song.tags, song_id(song.filename)
    return {
        "id": ident,
        "parent": album_of(song),
        "isDir": False,
        "title": song.title,
        "album": tags.album or None,
        "artist": song.artist or None,
        "track": tags.track or None,
        "discNumber": tags.disc or None,
        "year": tags.year or None,
        "genre": tags.genre or None,
        "coverArt": ident if tags.cover else None,
        "size": catalogue.sizes.get(song.filename),
        "contentType": kind_of(song.filename),
        "suffix": PurePath(song.filename).suffix.lstrip(".").lower(),
        "duration": song.duration,
        "bitRate": tags.bitrate or None,
        "playCount": song.plays,
        "created": when(song.added),
        "starred": when(song.added) if song.filename in catalogue.liked else None,
        "albumId": album_of(song),
        "artistId": artist_of(song),
        "type": "music",
        "isVideo": False,
    }


def songs_shape(songs: Iterable[Candidate], catalogue: Catalogue) -> list[dict[str, Any]]:
    return [song_shape(song, catalogue) for song in songs]


def album_shape(album: Album, catalogue: Catalogue) -> dict[str, Any]:
    """An album. Its artist has no id when nobody is named for a song, such as "Various Artists"."""
    artist = artist_id(album.artist)
    return {
        "id": album_id(album.name, album.artist),
        "name": album.name,
        "artist": album.artist or None,
        "artistId": artist if artist in catalogue.artists else None,
        "coverArt": song_id(album.file),
        "songCount": album.tracks,
        "duration": album.duration,
        "playCount": album.plays,
        "created": when(album.added),
        "year": album.year,
    }


def artist_shape(artist: Artist) -> dict[str, Any]:
    return {
        "id": artist_id(artist.name),
        "name": artist.name,
        "coverArt": song_id(artist.file),
        "albumCount": artist.albums,
    }


def playlist_shape(playlist: Playlist, user: str) -> dict[str, Any]:
    """A playlist without its songs. It counts those that are there, which are all that an app gets."""
    info, songs = playlist.info, playlist.songs
    of_songs = song_id(info.front[0]) if info.front else None
    return {
        "id": playlist_id(info.name),
        "name": info.name,
        "owner": user,
        "public": False,
        "songCount": len(songs),
        "duration": sum(song.duration for song in songs),
        "created": when(info.created),
        "changed": when(info.updated),
        "coverArt": cover_id(Path(info.cover)) if info.cover else of_songs,
    }

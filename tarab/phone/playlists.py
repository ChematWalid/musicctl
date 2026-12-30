"""The playlists of the library. They can only be read."""

from __future__ import annotations

from .answers import Data
from .asked import Asked
from .refusal import NOT_ALLOWED, Refusal
from .shapes import playlist_shape, songs_shape


def every(asked: Asked) -> Data:
    """`getPlaylists`"""
    found = asked.library.now().playlists.values()
    ordered = sorted(found, key=lambda playlist: playlist.info.sort_name)
    return {"playlists": {"playlist": [playlist_shape(playlist, asked.user) for playlist in ordered]}}


def one(asked: Asked) -> Data:
    """`getPlaylist`"""
    catalogue = asked.library.now()
    playlist = catalogue.playlist(asked.params.need("id"))
    songs = songs_shape(playlist.songs, catalogue)
    return {"playlist": playlist_shape(playlist, asked.user) | {"entry": songs}}


def change(_asked: Asked) -> Data:
    """Everything that would change one."""
    raise Refusal(NOT_ALLOWED, "Playlists are changed on the computer.")

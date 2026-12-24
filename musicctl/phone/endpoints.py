"""The table of what apps can ask for. There is nothing else, and each entry says what it does."""

from __future__ import annotations

from . import browsing, playlists, searching
from .answers import Data
from .asked import Asked, Endpoint

ROLES = {
    "scrobblingEnabled": True,
    "streamRole": True,
    "downloadRole": True,
    "adminRole": False,
    "settingsRole": False,
    "uploadRole": False,
    "playlistRole": False,
    "coverArtRole": False,
    "commentRole": False,
    "podcastRole": False,
    "jukeboxRole": False,
    "shareRole": False,
    "videoConversionRole": False,
}
"""What the user may do, by the names of the Subsonic API."""


def _nothing(_asked: Asked) -> Data:
    return {}


def _license(_asked: Asked) -> Data:
    return {"license": {"valid": True}}


def _extensions(_asked: Asked) -> Data:
    return {"openSubsonicExtensions": []}


def _user(asked: Asked) -> Data:
    """Only about the one who asks, whoever the request names."""
    return {"user": {"username": asked.user, **ROLES}}


ENDPOINTS: dict[str, Endpoint] = {
    "ping": Endpoint(_nothing),
    "getLicense": Endpoint(_license),
    "getOpenSubsonicExtensions": Endpoint(_extensions, public=True),
    "getUser": Endpoint(_user),
    "getMusicFolders": Endpoint(browsing.folders),
    "getGenres": Endpoint(browsing.genres),
    "getArtists": Endpoint(browsing.artists),
    "getArtist": Endpoint(browsing.artist),
    "getAlbumList2": Endpoint(browsing.album_list),
    "getAlbum": Endpoint(browsing.album),
    "getSong": Endpoint(browsing.song),
    "getRandomSongs": Endpoint(browsing.random_songs),
    "getSongsByGenre": Endpoint(browsing.songs_by_genre),
    "search3": Endpoint(searching.search),
    "getPlaylists": Endpoint(playlists.every),
    "getPlaylist": Endpoint(playlists.one),
    "createPlaylist": Endpoint(playlists.change),
    "updatePlaylist": Endpoint(playlists.change),
    "deletePlaylist": Endpoint(playlists.change),
}

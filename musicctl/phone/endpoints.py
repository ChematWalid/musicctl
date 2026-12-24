"""The table of what apps can ask for. There is nothing else, and each entry says what it does."""

from __future__ import annotations

from . import browsing, files, playlists, searching, telling, words
from .answers import Data
from .asked import Asked, Endpoint

EXTENSIONS = [{"name": "songLyrics", "versions": [1]}]
"""What there is of https://opensubsonic.github.io/docs/extensions/."""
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
    return {"openSubsonicExtensions": EXTENSIONS}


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
    "stream": Endpoint(files.song),
    "download": Endpoint(files.song),
    "getCoverArt": Endpoint(files.cover),
    "getLyrics": Endpoint(words.by_name),
    "getLyricsBySongId": Endpoint(words.by_id),
    "star": Endpoint(telling.star),
    "unstar": Endpoint(telling.unstar),
    "getStarred2": Endpoint(telling.starred),
    "scrobble": Endpoint(telling.scrobble),
    "createPlaylist": Endpoint(playlists.change),
    "updatePlaylist": Endpoint(playlists.change),
    "deletePlaylist": Endpoint(playlists.change),
}

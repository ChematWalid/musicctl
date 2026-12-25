"""The settings of `musicctl sync`, and the folders."""

from __future__ import annotations

from ..core.config import config_from_dict
from ..lyrics.fix import lyrics_after_sync
from ..platform import folders
from ..services.ytmusic import DEFAULT_AUTH_FILE
from ..smart.refresh import refreshes_after_sync
from ..sources.spotify.fetch import DEFAULT_QUERIES
from ..sync.engine import SyncOptions
from ..tagging.genres import MAX_GENRES
from . import choices
from .base import Setting

NOTHING = config_from_dict({})
"""What holds without a config file."""

SYNC = [
    Setting(
        "spotify.queries",
        "lines",
        "Spotify playlists to follow",
        list(DEFAULT_QUERIES),
        "One link per line: playlists, albums or your profile.",
        example="https://open.spotify.com/\u2026",
    ),
    Setting(
        "ytmusic.playlists",
        "lines",
        "YouTube Music playlists to follow",
        [],
        "One link per line, or \u201clibrary\u201d for all of yours (needs a login).",
        action="accounts",
        example="library",
    ),
    Setting(
        "spotify.include_liked",
        "switch",
        "Follow my Liked Songs on Spotify too",
        False,
        "Needs a login.",
        action="accounts",
    ),
    Setting(
        "sync.sync_delete",
        "switch",
        "Clean up the folders of playlists",
        SyncOptions.sync_delete,
        "Deletes files: when a song was removed there, its copy in the folder of the playlist goes too. "
        "The song itself stays in your library, and songs you added by hand stay.",
    ),
    Setting(
        "sync.remove_deleted_playlists",
        "switch",
        "Delete playlists that were deleted there",
        SyncOptions.remove_deleted_playlists,
        "Deletes files: the playlist here and its folder, not the songs. It can be undone.",
        "When a playlist is gone from the service, the next sync deletes it here too, with its folder. "
        "Playlists that you made here and the songs themselves stay.",
        action="undo",
    ),
    Setting(
        "sync.prune_orphans",
        "switch",
        "Delete songs that are in no playlist",
        SyncOptions.prune_orphans,
        "Deletes files for good: after each sync, every song that no playlist uses.",
        "Each sync then deletes every song of your library that is in no playlist, also those you added "
        "yourself. They cannot be brought back, so look at the preview first.",
        action="prune_orphans",
    ),
    Setting(
        "sync.link_mode",
        "choice",
        "Folders of playlists",
        NOTHING.link_mode,
        "Other players can read them. Folders that are there already stay when you choose none.",
        choices=choices.link_modes,
    ),
    Setting(
        "sync.playlist_numbering",
        "switch",
        "Number the songs in these folders",
        NOTHING.playlist_numbering,
        "\u201c001 - Song.mp3\u201d, for players that sort by name.",
    ),
    Setting("tagging.auto_genres", "switch", "Look up genres of new downloads", False),
    Setting("tagging.max_genres", "number", "Genres per song", MAX_GENRES, min=1),
    Setting("lyrics.after_sync", "switch", "Look up lyrics of new downloads", lyrics_after_sync),
    Setting(
        "sync.refresh_smart",
        "switch",
        "Fill smart playlists again after a sync",
        refreshes_after_sync,
        advanced=True,
    ),
    Setting(
        "sync.mpd_playlists_dir",
        "text",
        "Folder for the playlists of MPD",
        "",
        "Empty: none.",
        path="folder",
        advanced=True,
    ),
    Setting(
        "spotify.ignore_playlists",
        "lines",
        "Spotify playlists to leave out",
        [],
        "One link per line.",
        advanced=True,
    ),
    Setting("spotify.user_auth", "switch", "Log in to Spotify for each sync", False, advanced=True),
    Setting("spotify.client_id", "text", "Id of your own Spotify app", "", advanced=True),
    Setting(
        "ytmusic.auth_file",
        "text",
        "File with the YouTube Music login",
        DEFAULT_AUTH_FILE,
        path="file",
        advanced=True,
    ),
]
MOVE = "It only names the folder. To take along what is in it, move the library instead."
FOLDERS = [
    Setting(
        "paths.tracks_dir",
        "text",
        "Folder of the songs",
        folders.TRACKS,
        MOVE,
        action="move_library",
        path="folder",
        advanced=True,
    ),
    Setting(
        "paths.playlists_dir",
        "text",
        "Folder of the playlists",
        folders.PLAYLISTS,
        MOVE,
        action="move_library",
        path="folder",
        advanced=True,
    ),
    Setting(
        "paths.state_dir",
        "text",
        "Folder for what musicctl remembers",
        folders.STATE,
        path="folder",
        advanced=True,
    ),
]

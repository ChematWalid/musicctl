"""Where each setting is: the groups, their order and the order in them, for the GUI, the command and the guide."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Part:
    """
    Something among the settings that is no key of the config file.

    Attributes:
        name: What the groups and the GUI call it.
        command: What does the same in a terminal ("": only the GUI has it).
    """

    name: str
    label: str
    command: str = ""


@dataclass(frozen=True)
class Section:
    """Settings under one title: keys and names of `PARTS`, the usual ones first and the rare ones last."""

    title: str
    items: tuple[str, ...]


@dataclass(frozen=True)
class Group:
    """What the GUI shows as one page."""

    name: str
    sections: tuple[Section, ...]


PLAYERS_THERE_ARE = "sinks.*"
"""Stands for the settings of all players and services that are there, those of plugins too."""

PARTS = (
    Part("closing", "When the GUI closes"),
    Part("counting", "Count what I listen to", "musicctl timer enable watch"),
    Part("daily", "Make a new playlist each day", "musicctl timer enable daily"),
    Part("folders", "Folders of your library", "musicctl library"),
    Part("add_songs", "Add songs from a folder", "musicctl library add FOLDER"),
    Part("setup", "Run the setup again", "musicctl setup"),
    Part("logins", "Logins to services", "musicctl auth status"),
    Part("secrets", "Keys and passwords", "musicctl config secret"),
    Part("phone", "Play on the phone what is on this computer", "musicctl phone on"),
    Part("phone_login", "Address, user name and password for the app", "musicctl phone password"),
    Part("phone_apps", "Apps for the phone", "musicctl phone status"),
    Part("updates", "The version of musicctl, and whether there is a newer one", "musicctl update"),
    Part("other_values", "Other values in the config file", "musicctl config show"),
)

GROUPS = (
    Group(
        "Appearance",
        (
            Section("Light, dark and accent", ("gui.brightness", "gui.accent")),
            Section("Fonts", ("gui.font", "gui.title_font")),
            Section("Theme", ("gui.theme", "gui.keep_colours")),
        ),
    ),
    Group(
        "Playback",
        (
            Section("Playing music", ("play.player", "closing")),
            Section("What you listen to", ("counting", "history.source", "watch.players")),
        ),
    ),
    Group(
        "Recommendations",
        (
            Section("What you like", ("recommend.genres", "recommend.artists", "recommend.suggestions")),
            Section(
                "New playlist each day",
                (
                    "daily",
                    "recommend.daily",
                    "recommend.daily_days",
                    "recommend.daily_from",
                    "recommend.daily_size",
                    "recommend.daily_keep",
                    "recommend.daily_after",
                    "recommend.daily_spare",
                    "recommend.daily_trash_days",
                ),
            ),
        ),
    ),
    Group(
        "Library",
        (
            Section("Your library", ("folders", "library.liked")),
            Section("Add songs from a folder", ("add_songs",)),
            Section("Setup", ("setup",)),
            Section("Paths of the folders", ("paths.tracks_dir", "paths.playlists_dir", "paths.state_dir")),
        ),
    ),
    Group(
        "Downloads",
        (
            Section("New songs", ("download.format", "download.bitrate", "download.restrict")),
            Section("Where songs come from", ("download.cookies", "download.audio_providers")),
            Section("spotDL", ("download.threads", "download.extra_args")),
        ),
    ),
    Group(
        "Lyrics and tags",
        (
            Section(
                "Lyrics",
                (
                    "lyrics.after_sync",
                    "lyrics.line_sources",
                    "lyrics.word_sources",
                    "download.lyrics_providers",
                ),
            ),
            Section("Lyrics written down by listening", ("lyrics.whisper_model", "lyrics.whisper_cli")),
            Section(
                "Genres and covers",
                (
                    "tagging.auto_genres",
                    "tagging.max_genres",
                    "tagging.musicbrainz_api",
                    "tagging.coverart_api",
                ),
            ),
        ),
    ),
    Group(
        "Accounts",
        (
            Section("Logins", ("logins",)),
            Section("User names", ("listenbrainz.user", "lastfm.user", "listenbrainz.api_url")),
            Section("Keys and passwords", ("secrets",)),
            Section("Ways to log in", ("spotify.user_auth", "spotify.client_id", "ytmusic.auth_file")),
        ),
    ),
    Group(
        "Sync",
        (
            Section(
                "Playlists to follow",
                (
                    "spotify.queries",
                    "spotify.include_liked",
                    "ytmusic.playlists",
                    "spotify.ignore_playlists",
                ),
            ),
            Section(
                "What a sync deletes",
                ("sync.sync_delete", "sync.remove_deleted_playlists", "sync.prune_orphans"),
            ),
            Section("After a sync", ("sync.refresh_smart",)),
        ),
    ),
    Group(
        "Phone",
        (
            Section("Your songs on the phone", ("phone",)),
            Section("The way to the phone", ("phone.reach", "phone.port", "phone.user")),
            Section("What the app has to know", ("phone_login",)),
            Section("Apps", ("phone_apps",)),
        ),
    ),
    Group(
        "Players and devices",
        (
            Section("Playlists as folders", ("sync.link_mode", "sync.playlist_numbering")),
            Section("Copies of your playlists for others", (PLAYERS_THERE_ARE, "sync.mpd_playlists_dir")),
        ),
    ),
    Group("Updates", (Section("Updates of musicctl", ("updates", "update.mode")),)),
    Group("Plugins", (Section("Plugins", ("plugins.enabled", "other_values")),)),
)

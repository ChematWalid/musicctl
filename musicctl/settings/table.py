"""The settings, in groups and in the order to show them. Defaults and limits are those of the code that uses them."""

from __future__ import annotations

from ..core.config import config_from_dict, plugins_enabled
from ..core.daily_names import NAMES as DAYS
from ..core.liked import KNOWN
from ..download.ytdlp import AUDIO_FORMATS, LOSSLESS
from ..history.base import DEFAULT as ALL_PLAYS
from ..history.listenbrainz import API as LISTENBRAINZ
from ..lyrics.fix import DEFAULT_LINE_SOURCES, DEFAULT_WORD_SOURCES
from ..lyrics.transcribe import WHISPER_CLI
from ..services import phone
from ..services.daily import MAX_SIZE, DailySettings
from ..services.daily_cleanup import DELETE
from ..services.daily_from import FORMS
from ..services.daily_from import parse as parse_basis
from ..services.player import PLAYERS
from ..tagging.fill import COVER_API
from ..tagging.musicbrainz import API as MUSICBRAINZ
from . import choices
from .base import Needs, Setting
from .sinks import sink_settings
from .syncing import FOLDERS, SYNC

NOTHING = config_from_dict({})
"""What holds without a config file."""


PLAYING = [
    Setting("play.player", "choice", "Player", "", choices=choices.player_or_first),
]
PLAYS = [
    Setting(
        "history.source",
        "choice",
        "Plays that the statistics use",
        ALL_PLAYS,
        "Recommendations are based on them too.",
        choices=choices.history_sources,
    ),
    Setting(
        "watch.players",
        "lines",
        "Players whose plays are counted",
        lambda cfg: list(PLAYERS),
        "Their names on MPRIS, one per line.",
        advanced=True,
        choices=choices.players,
        others=True,
    ),
    Setting("listenbrainz.user", "text", "ListenBrainz user name", ""),
    Setting("lastfm.user", "text", "Last.fm user name", ""),
    Setting("listenbrainz.api_url", "text", "Address of ListenBrainz", LISTENBRAINZ, advanced=True),
]
YOUTUBE_LOGIN = (
    "Only when YouTube refuses downloads again and again. Choose a browser where you are logged in, or a file with "
    "cookies. YouTube then sees your account, and can block it for many downloads."
)
DOWNLOADS = [
    Setting("download.format", "choice", "Audio format", NOTHING.audio_format, choices=choices.audio_formats),
    Setting(
        "download.bitrate",
        "choice",
        "Quality",
        NOTHING.bitrate,
        example=NOTHING.bitrate,
        choices=choices.bitrates,
        others=True,
        needs=Needs("download.format", tuple(name for name in AUDIO_FORMATS if name not in LOSSLESS)),
    ),
    Setting(
        "download.cookies",
        "choice",
        "Login for YouTube",
        "",
        YOUTUBE_LOGIN,
        example="~/cookies.txt",
        path="file",
        choices=choices.youtube_logins,
        others=True,
    ),
    Setting(
        "download.audio_providers",
        "lines",
        "Where spotDL looks for the sound",
        [],
        "Tried in order. Without any, spotDL decides.",
        advanced=True,
        choices=choices.audio_providers,
        others=True,
    ),
    Setting(
        "download.lyrics_providers",
        "lines",
        "Where spotDL looks for lyrics",
        [],
        "Tried in order. Without any, spotDL decides.",
        advanced=True,
        choices=choices.lyrics_providers,
        others=True,
    ),
    Setting(
        "download.threads",
        "number",
        "Downloads at the same time",
        None,
        "Not set: spotDL decides.",
        advanced=True,
        min=1,
    ),
    Setting(
        "download.restrict",
        "text",
        "Characters in file names",
        "none",
        "The option --restrict of spotDL: strict, ascii or none.",
        advanced=True,
    ),
    Setting("download.extra_args", "lines", "More options for spotDL", [], "One per line.", advanced=True),
]
GOES = Needs("recommend.daily_after", (DELETE,))
DAILY = [
    Setting(
        "recommend.daily",
        "choice",
        "When the playlist of today is missing",
        DailySettings.daily,
        "What the GUI does then.",
        choices=choices.daily_modes,
    ),
    Setting(
        "recommend.daily_days",
        "lines",
        "Days with a new playlist",
        list(DailySettings.daily_days),
        choices=choices.weekdays,
    ),
    Setting(
        "recommend.daily_from",
        "lines",
        "Based on",
        list(DailySettings.daily_from),
        f"One per line: {FORMS}.",
        example="artist:Juno Reed",
        choices=choices.daily_bases,
        others=True,
        parse=parse_basis,
    ),
    Setting("recommend.daily_size", "number", "Songs in each", DailySettings.daily_size, min=1, max=MAX_SIZE),
    Setting(
        "recommend.daily_keep",
        "number",
        "How many days stay",
        DailySettings.daily_keep,
        "There is one playlist for each weekday.",
        min=1,
        max=len(DAYS),
    ),
    Setting(
        "recommend.daily_after",
        "choice",
        "Songs of a day when its playlist goes",
        DailySettings.daily_after,
        "A playlist goes when there are more days than may stay, and when its weekday is made again.",
        action="earlier_days",
        choices=choices.daily_after,
    ),
    Setting(
        "recommend.daily_spare",
        "lines",
        "Never delete",
        list(DailySettings.daily_spare),
        "They stay for good, also when no playlist has them later. As long as a playlist has a song, that of your "
        "liked songs too, it stays in any case. Which songs you listened to is known only while plays are "
        "counted; when nobody counted, the songs of that day stay.",
        action=choices.turn_counting_on,
        choices=choices.spared,
        needs=GOES,
    ),
    Setting(
        "recommend.daily_trash_days",
        "number",
        "Days to bring them back",
        DailySettings.daily_trash_days,
        "After that they are deleted for good.",
        min=1,
        needs=GOES,
    ),
]
HOME = [
    Setting(
        "recommend.genres",
        "lines",
        "Genres that you like",
        [],
        "Recommendations start from them, and from the artists, until you have played enough songs.",
        choices=choices.genres,
        others=True,
    ),
    Setting(
        "recommend.artists",
        "lines",
        "Artists that you like",
        [],
        "One per line. Both are sent to YouTube Music only when it is asked for recommendations.",
    ),
    Setting(
        "recommend.suggestions",
        "switch",
        "Show songs that you do not have yet",
        None,
        "To find them, the names of songs that you play, and the genres and artists that you like, are sent to "
        "YouTube Music, about once a day. "
        "Not set: the GUI asks.",
    ),
]
PHONE = [
    Setting(
        "phone.reach",
        "choice",
        "How the phone gets here",
        phone.DEFAULTS.reach,
        "With Tailscale, only this computer itself is asked, and Tailscale brings it to your phone.",
        choices=choices.phone_reach,
    ),
    Setting(
        "phone.port",
        "number",
        "Port",
        phone.DEFAULTS.port,
        "A part of the address. Only needed when another program has the same one.",
        advanced=True,
        min=phone.PORTS[0],
        max=phone.PORTS[-1],
    ),
    Setting("phone.user", "text", "User name for the app", phone.DEFAULTS.user, advanced=True),
]
OTHER = [
    Setting(
        "library.liked",
        "text",
        "Playlist of liked songs",
        "",
        f"Not set: the first of {', '.join(KNOWN)} that is there.",
        example=KNOWN[0],
    ),
    Setting(
        "lyrics.whisper_model",
        "text",
        "Model for writing lyrics down",
        "",
        "A model file of whisper.cpp.",
        path="file",
    ),
    Setting(
        "lyrics.whisper_cli",
        "text",
        "Program for writing lyrics down",
        WHISPER_CLI,
        path="file",
        advanced=True,
    ),
    Setting(
        "lyrics.line_sources",
        "lines",
        "Where to look for lyrics",
        list(DEFAULT_LINE_SOURCES),
        "Tried in order.",
        advanced=True,
        choices=choices.lyric_sources(words=False),
    ),
    Setting(
        "lyrics.word_sources",
        "lines",
        "Where to look for lyrics word by word",
        list(DEFAULT_WORD_SOURCES),
        "Tried in order.",
        advanced=True,
        choices=choices.lyric_sources(words=True),
    ),
    Setting("tagging.musicbrainz_api", "text", "Address of MusicBrainz", MUSICBRAINZ, advanced=True),
    Setting("tagging.coverart_api", "text", "Address of the cover archive", COVER_API, advanced=True),
    Setting(
        "plugins.enabled", "switch", "Use plugins", plugins_enabled({}), "Takes effect at the next start."
    ),
]


def groups() -> dict[str, list[Setting]]:
    """All settings by the heading they are under, with those of the players and services that are there now."""
    return {
        "Playing": PLAYING,
        "What you listen to": PLAYS,
        "Downloads": DOWNLOADS,
        "New recommendations each day": DAILY,
        "Home": HOME,
        "Sync": SYNC,
        "Phone": PHONE,
        "Other": OTHER,
        "Folders": FOLDERS,
        "Playlists for other players and services": sink_settings(),
    }


def find(key: str) -> Setting | None:
    """The setting with this name (None: musicctl does not know it, as those of a plugin)."""
    return next((setting for group in groups().values() for setting in group if setting.key == key), None)

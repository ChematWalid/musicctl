"""The values that settings and commands can have here, from the code that works with them."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from ..actions import Action
from ..core.adding import BOTTOM, ENDS, TOP
from ..core.config import MusicConfig
from ..core.daily_names import WEEKDAYS
from ..core.fsutil import LINK_MODES, NO_LINKS
from ..core.service_names import NAMES
from ..download.cookies import BROWSERS, UNREADABLE
from ..download.spotdl import AUDIO_PROVIDERS, LYRICS_PROVIDERS
from ..download.ytdlp import AUDIO_FORMATS
from ..errors import TarabError
from ..formats import FORMATS
from ..history import HISTORY
from ..history.base import DEFAULT
from ..lyrics.sources import LYRIC_SOURCES
from ..platform.links import no_symlinks
from ..platform.players import NOT_HERE
from ..platform.programs import UNREADABLE_BROWSERS, find_program
from ..remotes import REMOTES
from ..services import phone, timers
from ..services.daily import MODES
from ..services.daily_cleanup import DELETE, KEEP, SPARE
from ..services.player import PLAYERS
from ..services.seed_spec import MOST_PLAYED
from ..services.taste import GENRES
from ..services.ytmusic import PRIVACY_CHOICES
from ..themes import fonts as all_fonts
from ..themes.fields import COVER
from ..themes.store import BRIGHTNESS, OF_THEME
from ..themes.store import themes as all_themes
from ..updates.kinds import present as present_kind
from ..updates.mode import AUTO
from ..updates.mode import MODES as UPDATE_MODES
from .base import Choice

LABELS = {
    **{"vlc": "VLC", "audacious": "Audacious"},
    **{"mp3": "MP3", "opus": "Opus", "flac": "FLAC", "m4a": "M4A", "ogg": "Ogg", "wav": "WAV"},
    **{
        "all": "All on this computer",
        "mpris": "Counted by Tarab",
        "phone": "Heard on the phone",
        "imported": "Imported from Spotify",
    },
    **{"listenbrainz": "ListenBrainz", "lastfm": NAMES["lastfm"]},
    **{"ask": "Ask in the GUI", "auto": "Make it", "off": "Do nothing"},
    **{
        "hardlink": "Hard links, no extra space",
        "symlink": "Symbolic links",
        "m3u": "None, only playlist files",
    },
    **{"PRIVATE": "Private: only you", "UNLISTED": "Unlisted: who has the link", "PUBLIC": "Public"},
    **{
        "liked": "Songs that you like",
        "played": "Songs that you listened to",
        MOST_PLAYED: "What you play most",
    },
    **{"lrclib": "LRCLIB", "netease": "NetEase"},
    **{TOP: "At the top", BOTTOM: "At the bottom"},
    "subsonic": "Subsonic / Navidrome",
    "ytmusic": NAMES["ytmusic"],
    "jellyfin": "Jellyfin",
    "tailscale": "Through Tailscale: encrypted, from everywhere",
    "home": "In the network at home",
}
"""What values are called. One that is not here, as from a plugin, has its own name."""


def named(values: Iterable[str]) -> list[Choice]:
    """Choices that work everywhere."""
    return [Choice(value, LABELS.get(value, value)) for value in values]


def always(values: Iterable[str]) -> Callable[[MusicConfig], list[Choice]]:
    """The same for a setting."""
    return lambda cfg: named(values)


def _player(name: str) -> Choice:
    here, installed = name not in NOT_HERE, find_program(PLAYERS[name][0]) is not None
    label = LABELS.get(name, name)
    why = "" if installed else f"{label} is not installed" if here else f"there is no {label} for this system"
    return Choice(name, label, here and installed, here, why)


def players(cfg: MusicConfig) -> list[Choice]:
    """The players that Tarab can start."""
    return [_player(name) for name in PLAYERS]


def player_or_first(cfg: MusicConfig) -> list[Choice]:
    """The same, and none: then it is the first that is installed."""
    return [Choice("", "First one installed"), *players(cfg)]


def youtube_logins(cfg: MusicConfig) -> list[Choice]:
    """Nothing, or a browser whose login yt-dlp can read."""
    danger = (
        "YouTube then sees your account whenever Tarab searches or downloads there, and can block it for many "
        "downloads."
    )
    browsers = [
        Choice(name, name.title(), here=False, usable=False, why=UNREADABLE)
        if name in UNREADABLE_BROWSERS
        else Choice(name, name.title(), danger=danger)
        for name in BROWSERS
    ]
    return [Choice("", "None"), *browsers]


def history_sources(cfg: MusicConfig) -> list[Choice]:
    """Where plays can come from, the default first."""
    names = sorted(HISTORY.names(), key=lambda name: name != DEFAULT)
    return [_history_source(name, cfg) for name in names]


def _history_source(name: str, cfg: MusicConfig) -> Choice:
    provider, here = HISTORY.get(name), name not in NOT_HERE
    usable = name == DEFAULT or provider.configured(cfg)
    missing = "it has no plays yet" if provider.local else "no user name is set for it"
    why = "" if usable else missing if here else f"there is no {name} for this system"
    return Choice(name, LABELS.get(name, name), usable, here, why)


def link_modes(cfg: MusicConfig) -> list[Choice]:
    """How the folders of playlists get their songs."""
    why = no_symlinks()
    return [
        Choice(mode, LABELS[mode], not (mode == "symlink" and why), why=why if mode == "symlink" else "")
        for mode in (*LINK_MODES, NO_LINKS)
    ]


def lyric_sources(words: bool) -> Callable[[MusicConfig], list[Choice]]:
    """The services with lyrics, for `words` only those that time each word."""
    return lambda cfg: named(name for name, s in LYRIC_SOURCES.items() if s.provides_words or not words)


def turn_counting_on(cfg: MusicConfig) -> Action:
    """The action that counts plays all the time ("": it is on, or this system cannot do it)."""
    try:
        now = timers.status(cfg, "watch")
    except TarabError:
        return ""
    return "" if now.enabled or now.running else "count_plays"


def daily_after(cfg: MusicConfig) -> list[Choice]:
    """What becomes of the songs of a day."""
    danger = (
        "From then on, the songs that a daily playlist downloaded go when that playlist goes. Songs that you "
        "saved, that another playlist has or that play now always stay, and so does what you choose below. "
        "The others can be brought back for some days; then they are deleted for good. The days that are "
        "there already are not touched, unless you include them."
    )
    return [Choice(KEEP, "They stay in the library"), Choice(DELETE, "They are deleted", danger=danger)]


def phone_reach(cfg: MusicConfig) -> list[Choice]:
    """How the phone gets to this computer."""
    danger = (
        "Anybody in the same network can then try to log in, and the way to the phone is not encrypted: in a "
        "network that is not yours, somebody can overhear the login and use it again. Choose it only for your "
        "own network at home."
    )
    return [Choice(way, LABELS[way], danger=danger if way == "home" else "") for way in phone.HOSTS]


def playlist_formats(cfg: MusicConfig) -> list[Choice]:
    """The formats of playlist files."""
    return [Choice(name, found.description) for name, found in FORMATS.items()]


ends = always(ENDS)
audio_formats = always(AUDIO_FORMATS)
bitrates = always(("320k", "256k", "192k", "128k"))
audio_providers = always(AUDIO_PROVIDERS)
lyrics_providers = always(LYRICS_PROVIDERS)
daily_modes = always(MODES)
weekdays = always(WEEKDAYS)
spared = always(SPARE)
genres = always(GENRES)
daily_bases = always((MOST_PLAYED,))
privacy = always(PRIVACY_CHOICES)


def remotes(cfg: MusicConfig) -> list[Choice]:
    """The services whose playlists can be compared and pulled, YouTube Music first as it needs no server."""
    return named(sorted(REMOTES.names(), key=lambda name: (name != "ytmusic", name)))


def themes(cfg: MusicConfig) -> list[Choice]:
    """The looks of the GUI; one with a damaged file says so."""
    return [Choice(it.name, it.name, not it.problem, why=it.problem) for it in all_themes(cfg)]


def brightness(cfg: MusicConfig) -> list[Choice]:
    """Whether a theme is light or dark."""
    return [Choice(value, label) for value, label in BRIGHTNESS.items()]


def accents(cfg: MusicConfig) -> list[Choice]:
    """Where the accent comes from, besides a colour."""
    return [Choice(OF_THEME, "As the theme says"), Choice(COVER, "From the cover that plays")]


def fonts(name: str) -> Callable[[MusicConfig], list[Choice]]:
    """The usual font and those that are installed, for the setting `name` of the group `gui`."""

    def found(cfg: MusicConfig) -> list[Choice]:
        there = [Choice(it.name, it.name, about=all_fonts.missing(it)) for it in all_fonts.installed()]
        chosen = all_fonts.chosen(cfg, name)
        gone = [Choice(chosen, chosen, False, why="not installed")] * (all_fonts.named(chosen) is None)
        return [Choice("", "The usual font"), *there, *(gone if chosen else [])]

    return found


def update_modes(cfg: MusicConfig) -> list[Choice]:
    """Who looks for new versions of Tarab. It cannot update by itself where it cannot update at all."""
    why = present_kind().lasting_problem()
    return [
        Choice(mode, label, not (mode == AUTO and why), why=why if mode == AUTO else "")
        for mode, label in UPDATE_MODES.items()
    ]

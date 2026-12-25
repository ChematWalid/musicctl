"""The settings of the players and services that get the playlists: `[sinks.NAME]`."""

from __future__ import annotations

from dataclasses import replace

from ..platform.players import NOT_HERE
from ..services.ytmusic import PRIVACY_CHOICES
from ..sinks import SINKS
from ..sinks.audacious import DEFAULT_DIR as AUDACIOUS
from ..sinks.cmus import DEFAULT_DIR as CMUS
from ..sinks.folder import ABSOLUTE, DEFAULT_FORMAT
from ..sinks.termusic import DEFAULT_CONFIG as TERMUSIC
from ..transcode import parse_profile
from . import choices
from .base import Needs, Setting


def _only(where: str) -> Setting:
    return Setting(
        "playlists", "lines", f"Only these playlists {where}", [], "One per line. Without any: all."
    )


OPTIONS = {
    "cmus": [Setting("dir", "text", "Folder of cmus", CMUS, path="folder")],
    "audacious": [Setting("dir", "text", "Folder of Audacious", AUDACIOUS, path="folder")],
    "termusic": [Setting("config", "text", "Config file of termusic", TERMUSIC, path="file")],
    "folder": [
        Setting("dir", "text", "Folder for these files", "", example="~/Music/Playlists-XSPF", path="folder"),
        Setting(
            "format", "choice", "Format of these files", DEFAULT_FORMAT, choices=choices.playlist_formats
        ),
        Setting("absolute", "switch", "Name songs by their whole path", ABSOLUTE),
    ],
    "device": [
        Setting("dir", "text", "Folder of the device", "", example="~/Sync/Phone/Music", path="folder"),
        Setting(
            "transcode",
            "text",
            "Convert the songs for the device",
            "",
            "Such as \u201copus 128k\u201d or \u201cmp3 320k\u201d (needs ffmpeg). Empty: as they are.",
            example="opus 128k",
            parse=parse_profile,
        ),
        _only("on the device"),
    ],
    "subsonic": [
        Setting("url", "text", "Address of Subsonic", "", example="http://localhost:4533"),
        Setting("user", "text", "User name on Subsonic", ""),
        _only("on Subsonic"),
    ],
    "jellyfin": [
        Setting("url", "text", "Address of Jellyfin", "", example="http://localhost:8096"),
        Setting("user_id", "text", "Id of the user on Jellyfin", ""),
        _only("on Jellyfin"),
    ],
    "ytmusic": [
        _only("on YouTube Music"),
        Setting(
            "privacy", "choice", "Who can see new playlists", PRIVACY_CHOICES[0], choices=choices.privacy
        ),
    ],
}
"""What each one has besides `enabled`, by its name in `[sinks]`."""

WHOM = {
    "audacious": "Audacious",
    "device": "a phone or another device",
    "folder": "any program, as files",
    "jellyfin": "Jellyfin",
    "mpd": "MPD",
    "subsonic": "Subsonic or Navidrome",
    "ytmusic": "YouTube Music",
}
"""Whom the playlists are for, where the name does not say it well."""


def sink_settings() -> list[Setting]:
    """All of them, those of plugins with what every one has."""
    found = []
    for name, sink in SINKS.items():
        if name in NOT_HERE:
            continue
        switch = f"sinks.{name}.enabled"
        label = f"Playlists for {WHOM.get(name, name)}"
        found.append(
            Setting(switch, "switch", label, sink.default_enabled, help=sink.description, advanced=True)
        )
        found += [
            replace(option, key=f"sinks.{name}.{option.key}", advanced=True, needs=Needs(switch, (True,)))
            for option in OPTIONS.get(name, [])
        ]
    return found

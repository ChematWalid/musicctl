"""Finding a setting by words, also by those that people use for it and musicctl does not."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

CALLED = {
    "gui.theme": "look appearance design skin colours colors dark mode night import editor",
    "gui.brightness": "dark mode night light mode day look appearance",
    "gui.accent": "colours colors highlight look appearance",
    "gui.keep_colours": "colors contrast accessibility readable",
    "play.player": "mpv vlc program application sound",
    "closing": "close quit exit background tray keep playing stop",
    "counting": "scrobble scrobbling history plays statistics track",
    "history.source": "scrobbles stats counts listening",
    "watch.players": "scrobble mpris spotify browser",
    "recommend.genres": "taste style",
    "recommend.artists": "taste bands singers",
    "recommend.suggestions": "discover recommended privacy youtube",
    "daily": "recommendations mix automatic time timer schedule",
    "recommend.daily_days": "weekday monday schedule",
    "recommend.daily_from": "seed genre artist",
    "recommend.daily_size": "number length how many",
    "recommend.daily_after": "delete remove clean up space",
    "recommend.daily_trash_days": "undo restore trash",
    "folders": "folder directory location path disk drive move storage space trash",
    "library.liked": "favourites favorites hearts",
    "add_songs": "import files existing music",
    "setup": "start first guide wizard welcome programs",
    "paths.tracks_dir": "folder directory location path music storage",
    "paths.playlists_dir": "folder directory location path storage",
    "paths.state_dir": "folder directory location path cache data database",
    "download.format": "mp3 flac opus file type codec",
    "download.bitrate": "quality kbps sound size",
    "download.cookies": "login browser blocked bot age",
    "download.threads": "speed parallel faster",
    "download.restrict": "names special characters",
    "lyrics.after_sync": "text words karaoke automatic",
    "lyrics.line_sources": "text words providers services",
    "lyrics.word_sources": "text karaoke providers services",
    "lyrics.whisper_model": "speech ai transcribe recognition",
    "lyrics.whisper_cli": "speech ai transcribe recognition",
    "tagging.auto_genres": "tags metadata automatic",
    "tagging.max_genres": "tags metadata number",
    "tagging.musicbrainz_api": "server url tags metadata",
    "tagging.coverart_api": "server url artwork album pictures",
    "logins": "login log in sign out account connect spotify youtube music last.fm lastfm password",
    "secrets": "api key token password credentials login secret",
    "listenbrainz.user": "account profile login scrobble",
    "lastfm.user": "account profile login scrobble",
    "listenbrainz.api_url": "server url",
    "spotify.user_auth": "login account",
    "spotify.client_id": "login account api key developer",
    "ytmusic.auth_file": "login account headers",
    "spotify.queries": "import subscribe links",
    "ytmusic.playlists": "import subscribe links",
    "spotify.include_liked": "favourites favorites hearts",
    "spotify.ignore_playlists": "exclude skip",
    "sync.sync_delete": "remove",
    "sync.prune_orphans": "remove unused clean up space",
    "sync.remove_deleted_playlists": "remove",
    "sync.link_mode": "hardlink symlink copies m3u space",
    "sync.playlist_numbering": "numbers order sort",
    "phone": "mobile android iphone ios app stream remote",
    "phone.reach": "mobile network wifi tailscale vpn remote",
    "phone.port": "mobile network address",
    "phone.user": "mobile login name",
    "phone_login": "mobile address password user name url server",
    "phone_apps": "mobile android iphone ios subsonic navidrome",
    "plugins.enabled": "extensions addons add-ons",
    "other_values": "raw unknown config.toml",
}
"""What people call a setting or a part, besides what it is called here."""


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())


def words(name: str, texts: Iterable[str]) -> str:
    """All that `name` can be found by: `texts` and what people call it, each word once."""
    return " ".join(dict.fromkeys(_words(" ".join([name, *texts, CALLED.get(name, "")]))))


def is_found(it: dict[str, Any], wanted: str) -> bool:
    """Whether each word of `wanted` begins one of the words of `it`."""
    known = it["words"].split()
    return all(any(word.startswith(typed) for word in known) for typed in _words(wanted))


def narrowed(found: dict[str, Any], wanted: str) -> dict[str, Any]:
    """Of what `describe.options` gives, the settings and parts that `wanted` finds, and only their groups."""
    settings = [it for it in found["settings"] if is_found(it, wanted)]
    parts = [it for it in found["parts"] if is_found(it, wanted)]
    names = {it["key"] for it in settings} | {it["name"] for it in parts}
    groups = []
    for group in found["groups"]:
        sections = [{**s, "items": [i for i in s["items"] if i in names]} for s in group["sections"]]
        if sections := [section for section in sections if section["items"]]:
            groups.append({**group, "sections": sections})
    return {**found, "settings": settings, "parts": parts, "groups": groups}

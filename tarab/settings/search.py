"""Finding a setting by words, also by those that people use for it and Tarab does not."""

from __future__ import annotations

import re
from collections.abc import Iterable
from itertools import takewhile
from typing import Any

CALLED = {
    "gui.theme": "look appearance design skin colours colors dark mode darkmode night import editor",
    "gui.brightness": "dark mode darkmode night light mode day look appearance",
    "gui.accent": "colours colors highlight look appearance",
    "gui.font": "typeface letters text family typography look appearance",
    "gui.title_font": "typeface letters headings headlines typography look appearance",
    "gui.keep_colours": "colors contrast accessibility readable",
    "play.player": "mpv vlc program application sound",
    "closing": "close quit exit background tray keep playing stop",
    "counting": "scrobble scrobbling history plays statistics track",
    "history.source": "scrobbles stats counts listening",
    "watch.players": "scrobble mpris spotify browser",
    "recommend.genres": "taste style",
    "recommend.artists": "taste bands singers",
    "recommend.suggestions": "discover recommended privacy youtube",
    "daily": "every day recommendations mix automatic time timer schedule",
    "recommend.daily_days": "weekday monday schedule",
    "recommend.daily_from": "seed genre artist",
    "recommend.daily_size": "number length how many",
    "recommend.daily_after": "delete remove clean up space",
    "recommend.daily_trash_days": "undo restore trash",
    "folders": "download folder directory location path disk drive move storage space trash",
    "library.add_to": "top bottom start end first last position order new songs",
    "library.liked": "likes favourites favorites hearts",
    "add_songs": "import files existing music",
    "setup": "start first guide wizard welcome programs",
    "paths.tracks_dir": "folder directory location path music storage",
    "paths.playlists_dir": "folder directory location path storage",
    "paths.state_dir": "folder directory location path cache data database",
    "download.format": "mp3 flac opus file type codec",
    "download.bitrate": "audio quality bit rate kbps sound size",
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
    "logins": "login log in sign out logout signin signout account connect spotify youtube music last.fm lastfm password",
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
    "updates": "upgrade new release check version changelog",
    "update.mode": "upgrade automatic automatically release check internet privacy",
    "plugins.enabled": "extensions addons add-ons",
    "other_values": "raw unknown config.toml",
}
"""What people call a setting or a part, besides what it is called here."""


SHORTEST = 5
"""In a shorter word one other letter makes another word."""


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold().replace("-", ""))


def _one_off(typed: str, known: str) -> bool:
    """Whether `typed` begins `known` but for one letter that is wrong, missing or too many."""
    if len(known) < SHORTEST or len(typed) < SHORTEST - 1:
        return False
    same = sum(1 for _ in takewhile(lambda pair: pair[0] == pair[1], zip(typed, known, strict=False)))
    wrong = known[same + 1 :].startswith(typed[same + 1 :])
    missing = known[same + 1 :].startswith(typed[same:])
    too_many = known[same:].startswith(typed[same + 1 :])
    return wrong or missing or too_many


def words(name: str, texts: Iterable[str]) -> str:
    """All that `name` can be found by: `texts` and what people call it, each word once."""
    return " ".join(dict.fromkeys(_words(" ".join([name, *texts, CALLED.get(name, "")]))))


def begins(typed: str, known: str, near: bool = False) -> bool:
    """Whether there are words in `typed`, and each begins one of `known`; if `near`, one letter may be wrong."""
    wanted, there = _words(typed), _words(known)
    fits = [any(it.startswith(word) or (near and _one_off(word, it)) for it in there) for word in wanted]
    return bool(fits) and all(fits)


def narrowed(found: dict[str, Any], wanted: str) -> dict[str, Any]:
    """
    Of what `describe.options` gives, the settings and parts that `wanted` finds, and only their groups.

    One wrong letter in a word is forgiven when nothing has the words as they are.
    """
    near = not any(begins(wanted, it["words"]) for it in [*found["settings"], *found["parts"]])
    settings = [it for it in found["settings"] if begins(wanted, it["words"], near)]
    parts = [it for it in found["parts"] if begins(wanted, it["words"], near)]
    names = {it["key"] for it in settings} | {it["name"] for it in parts}
    groups = []
    for group in found["groups"]:
        sections = [{**s, "items": [i for i in s["items"] if i in names]} for s in group["sections"]]
        if sections := [section for section in sections if section["items"]]:
            groups.append({**group, "sections": sections})
    return {**found, "settings": settings, "parts": parts, "groups": groups}

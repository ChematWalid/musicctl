"""
Last.fm: read recent tracks and scrobble.

Config: `[lastfm] user = "name"`; secrets `lastfm.api_key` and `lastfm.api_secret`
(https://www.last.fm/api/account/create). Scrobbling also needs a session key from
`musicctl auth lastfm` (two steps: open the printed URL, then `--finish`).
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.secrets import require_secret
from ..errors import MusicctlError
from ..platform.reading import read_json_if_there
from ..sinks.http import build_url, request_json
from .base import HISTORY, Play

log = logging.getLogger("musicctl")

API = "https://ws.audioscrobbler.com/2.0/"
AUTH_URL = "https://www.last.fm/api/auth/?api_key={key}&token={token}"
PAGE = 200
SCROBBLE_BATCH = 50


ENDED = 9
REFUSED = (4, ENDED, 14, 15)
"""API errors that a new login solves."""


class LastFMError(MusicctlError):
    """An error the API answered with; `code` is Last.fm's own number."""

    def __init__(self, method: str | None, answer: dict[str, Any]) -> None:
        self.code = answer["error"]
        ended = "Your login at Last.fm has ended. " if self.code == ENDED else ""
        super().__init__(
            f"{ended}Last.fm {method} failed: {answer.get('message')}",
            action="login_lastfm" if self.code in REFUSED else "",
        )


def sign(params: dict[str, str], secret: str) -> str:
    """Last.fm API signature: md5 of sorted key+value pairs plus the secret."""
    raw = "".join(f"{k}{params[k]}" for k in sorted(params) if k not in ("format", "callback")) + secret
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def session_path(cfg: MusicConfig) -> Path:
    """Where the session key (and pending auth token) are stored."""
    return cfg.state_dir / "lastfm_session.json"


def _stored(cfg: MusicConfig) -> dict[str, str]:
    """Session key and pending token from `session_path` (empty when missing or damaged)."""
    path = session_path(cfg)
    try:
        return dict(read_json_if_there(path, {}))
    except (ValueError, TypeError) as exc:
        log.warning("Ignoring unreadable %s: %s", path, exc)
        return {}


def call(params: dict[str, str], method: str = "GET", signed: bool = False) -> dict[str, Any]:
    """
    Call the API with `format=json`; raises on Last.fm error responses.

    An HTTP error comes with the reason in its answer.
    """
    params = {**params, "api_key": require_secret("lastfm.api_key")}
    if signed:
        params["api_sig"] = sign(params, require_secret("lastfm.api_secret"))
    params["format"] = "json"
    try:
        if method == "POST":
            data = request_json("POST", API, form=params)
        else:
            data = request_json("GET", build_url(API, "", list(params.items())))
    except MusicctlError as exc:
        data = _answer(exc)
        if "error" not in data:
            raise
    if isinstance(data, dict) and "error" in data:
        raise LastFMError(params.get("method"), data)
    return data or {}


def _answer(exc: MusicctlError) -> dict[str, Any]:
    """The JSON object that came with a failed request ({} when there is none)."""
    if not isinstance(exc.__cause__, HTTPError):
        return {}
    try:
        data = json.loads(exc.__cause__.read())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def session_user(cfg: MusicConfig) -> str:
    """Ask Last.fm whose session is saved. Raises `LastFMError` when it is not accepted."""
    info = call({"method": "user.getInfo", "sk": str(_stored(cfg).get("key"))}, signed=True)
    return str(info["user"]["name"])


def start_auth(cfg: MusicConfig) -> str:
    """Step 1: get a request token, remember it next to a working session, return the URL to open."""
    token = str(call({"method": "auth.getToken"}, signed=True)["token"])
    atomic_write_text(session_path(cfg), json.dumps({**_stored(cfg), "pending_token": token}))
    session_path(cfg).chmod(0o600)
    return AUTH_URL.format(key=require_secret("lastfm.api_key"), token=token)


def finish_auth(cfg: MusicConfig) -> str:
    """Step 2: exchange the approved token for a session key; returns the user name."""
    path = session_path(cfg)
    pending = _stored(cfg).get("pending_token")
    if not pending:
        raise MusicctlError(
            "No login was started: approve access in the browser first.", action="login_lastfm"
        )
    session = call({"method": "auth.getSession", "token": str(pending)}, signed=True)["session"]
    atomic_write_text(path, json.dumps({"key": session["key"], "name": session["name"]}))
    path.chmod(0o600)
    return str(session["name"])


class LastFM:
    """Last.fm history provider and scrobble target."""

    name = "lastfm"
    local = False

    def configured(self, cfg: MusicConfig) -> bool:
        """True when `[lastfm] user` is set."""
        return bool(cfg.section("lastfm").get("user"))

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Scrobbles after `since`, oldest first (skips the 'now playing' entry)."""
        user = cfg.section("lastfm").get("user")
        if not user:
            raise MusicctlError("Your Last.fm user name is not set.", action="edit_settings")
        plays: list[Play] = []
        page, total_pages = 1, 1
        while page <= total_pages:
            params = {
                "method": "user.getRecentTracks",
                "user": str(user),
                "limit": str(PAGE),
                "page": str(page),
            }
            if since is not None:
                params["from"] = str(int(since.timestamp()) + 1)
            data = call(params).get("recenttracks", {})
            total_pages = int(data.get("@attr", {}).get("totalPages", 1) or 1)
            tracks = data.get("track", [])
            for item in [tracks] if isinstance(tracks, dict) else tracks:
                if "date" in item:
                    plays.append(self._to_play(item))
            page += 1
        return sorted(plays, key=lambda p: p.played_at)

    def _to_play(self, item: dict[str, Any]) -> Play:
        artist = item.get("artist", {})
        return Play(
            datetime.fromtimestamp(int(item["date"]["uts"]), UTC),
            str(artist.get("#text") or artist.get("name") or ""),
            str(item.get("name", "")),
        )

    def _session_key(self, cfg: MusicConfig) -> str:
        key = _stored(cfg).get("key")
        if not key:
            raise MusicctlError("You are not logged in to Last.fm.", action="login_lastfm")
        return str(key)

    def now_playing(self, cfg: MusicConfig, play: Play) -> None:
        """Show `play` as the current track (it is not stored as a scrobble)."""
        params = {
            "method": "track.updateNowPlaying",
            "sk": self._session_key(cfg),
            "artist": play.artist or "Unknown",
            "track": play.title,
        }
        if play.duration:
            params["duration"] = str(play.duration)
        call(params, method="POST", signed=True)

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        """Scrobble `plays` in batches of 50; returns how many were accepted."""
        key = self._session_key(cfg)
        accepted = 0
        for start in range(0, len(plays), SCROBBLE_BATCH):
            params = {"method": "track.scrobble", "sk": key}
            for i, p in enumerate(plays[start : start + SCROBBLE_BATCH]):
                params[f"artist[{i}]"] = p.artist or "Unknown"
                params[f"track[{i}]"] = p.title
                params[f"timestamp[{i}]"] = str(int(p.played_at.timestamp()))
                if p.duration:
                    params[f"duration[{i}]"] = str(p.duration)
            result = call(params, method="POST", signed=True)
            accepted += int(result.get("scrobbles", {}).get("@attr", {}).get("accepted", 0))
        return accepted


HISTORY.register("lastfm", LastFM())

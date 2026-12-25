"""
ListenBrainz: read listens and submit scrobbles.

Config: `[listenbrainz] user = "name"`; token from secret `listenbrainz.token`
(https://listenbrainz.org/settings/). Reading public listens needs no token.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any
from urllib.error import HTTPError

from ..core.config import MusicConfig
from ..core.secrets import get_secret, require_secret
from ..errors import MusicctlError
from ..sinks.http import build_url, request_json
from .base import HISTORY, Play

API = "https://api.listenbrainz.org"
PAGE = 1000
SUBMIT_BATCH = 100

log = logging.getLogger("musicctl")


def api_base(cfg: MusicConfig) -> str:
    """`[listenbrainz] api_url` (for self-hosted instances), default the public API."""
    return str(cfg.section("listenbrainz").get("api_url", API))


def _ask(method: str, url: str, headers: dict[str, str], body: Any = None) -> Any:
    """`request_json`, which says it when the token is refused."""
    try:
        return request_json(method, url, headers, body)
    except MusicctlError as exc:
        if isinstance(exc.__cause__, HTTPError) and exc.__cause__.code == HTTPStatus.UNAUTHORIZED:
            raise MusicctlError(
                f"ListenBrainz does not accept your token. {exc}", action="set_secret"
            ) from exc
        raise


def _is_refused(exc: MusicctlError) -> bool:
    return isinstance(exc.__cause__, HTTPError) and exc.__cause__.code == HTTPStatus.BAD_REQUEST


class ListenBrainz:
    """ListenBrainz history provider and scrobble target."""

    name = "listenbrainz"
    local = False

    def configured(self, cfg: MusicConfig) -> bool:
        """True when `[listenbrainz] user` is set."""
        return bool(cfg.section("listenbrainz").get("user"))

    def _headers(self) -> dict[str, str]:
        token = get_secret("listenbrainz.token")
        return {"Authorization": f"Token {token}"} if token else {}

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Listens after `since`, paging backwards from now; oldest first."""
        user = cfg.section("listenbrainz").get("user")
        if not user:
            raise MusicctlError("Your ListenBrainz user name is not set.", action="edit_settings")
        plays: list[Play] = []
        max_ts: int | None = None
        while True:
            params = [("count", str(PAGE))] + ([("max_ts", str(max_ts))] if max_ts else [])
            if since is not None:
                params.append(("min_ts", str(int(since.timestamp()))))
            data = _ask("GET", build_url(api_base(cfg), f"/1/user/{user}/listens", params), self._headers())
            listens = (data or {}).get("payload", {}).get("listens", [])
            plays += [self._to_play(item) for item in listens]
            if len(listens) < PAGE:
                break
            max_ts = int(listens[-1]["listened_at"])
        return sorted(plays, key=lambda p: p.played_at)

    def _to_play(self, item: dict[str, Any]) -> Play:
        meta = item.get("track_metadata", {})
        info = meta.get("additional_info", {})
        return Play(
            datetime.fromtimestamp(int(item["listened_at"]), UTC),
            str(meta.get("artist_name", "")),
            str(meta.get("track_name", "")),
            duration=int(info.get("duration_ms", 0)) // 1000,
            player=str(info.get("media_player", "")),
        )

    def _metadata(self, play: Play) -> dict[str, Any]:
        length = {"duration_ms": play.duration * 1000} if play.duration else {}
        return {
            "artist_name": play.artist or "Unknown",
            "track_name": play.title,
            "additional_info": {
                **length,
                "media_player": play.player,
                "submission_client": "musicctl",
            },
        }

    def _post(self, cfg: MusicConfig, listen_type: str, payload: list[dict[str, Any]]) -> None:
        headers = {"Authorization": f"Token {require_secret('listenbrainz.token')}"}
        url = build_url(api_base(cfg), "/1/submit-listens")
        _ask("POST", url, headers, {"listen_type": listen_type, "payload": payload})

    def now_playing(self, cfg: MusicConfig, play: Play) -> None:
        """Show `play` as the current track (it is not stored as a listen)."""
        self._post(cfg, "playing_now", [{"track_metadata": self._metadata(play)}])

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        """Submit `plays` as listens; returns how many were accepted."""
        batches = (plays[start : start + SUBMIT_BATCH] for start in range(0, len(plays), SUBMIT_BATCH))
        return sum(self._submit_batch(cfg, batch) for batch in batches)

    def _submit_batch(self, cfg: MusicConfig, batch: list[Play]) -> int:
        """
        One play that ListenBrainz refuses must not hold back all later ones: it is left out, with a warning.

        When it refuses every one of them, the fault is another, and none is given up.
        """
        try:
            self._post_listens(cfg, batch)
            return len(batch)
        except MusicctlError as exc:
            if not _is_refused(exc) or len(batch) == 1:
                raise
            refused = [play for play in batch if not self._is_taken(cfg, play)]
            if len(refused) == len(batch):
                raise
        for play in refused:
            log.warning("ListenBrainz does not take this play, so it is left out: %s", play.label)
        return len(batch) - len(refused)

    def _is_taken(self, cfg: MusicConfig, play: Play) -> bool:
        try:
            self._post_listens(cfg, [play])
        except MusicctlError as exc:
            if not _is_refused(exc):
                raise
            return False
        return True

    def _post_listens(self, cfg: MusicConfig, plays: list[Play]) -> None:
        payload = [
            {"listened_at": int(p.played_at.timestamp()), "track_metadata": self._metadata(p)} for p in plays
        ]
        self._post(cfg, "import", payload)


HISTORY.register("listenbrainz", ListenBrainz())

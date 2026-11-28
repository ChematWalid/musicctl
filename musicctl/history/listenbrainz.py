"""
ListenBrainz: read listens and submit scrobbles.

Config: `[listenbrainz] user = "name"`; token from secret `listenbrainz.token`
(https://listenbrainz.org/settings/). Reading public listens needs no token.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..core.config import MusicConfig
from ..core.secrets import get_secret, require_secret
from ..errors import MusicctlError
from ..sinks.http import build_url, request_json
from .base import HISTORY, Play

API = "https://api.listenbrainz.org"
PAGE = 1000
SUBMIT_BATCH = 100


def api_base(cfg: MusicConfig) -> str:
    """`[listenbrainz] api_url` (for self-hosted instances), default the public API."""
    return str(cfg.section("listenbrainz").get("api_url", API))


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
            raise MusicctlError("Set [listenbrainz] user in config.toml.")
        plays: list[Play] = []
        max_ts: int | None = None
        while True:
            params = [("count", str(PAGE))] + ([("max_ts", str(max_ts))] if max_ts else [])
            if since is not None:
                params.append(("min_ts", str(int(since.timestamp()))))
            data = request_json(
                "GET", build_url(api_base(cfg), f"/1/user/{user}/listens", params), self._headers()
            )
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

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        """Submit `plays` as listens; returns how many were accepted."""
        headers = {"Authorization": f"Token {require_secret('listenbrainz.token')}"}
        url = build_url(api_base(cfg), "/1/submit-listens")
        for start in range(0, len(plays), SUBMIT_BATCH):
            batch = plays[start : start + SUBMIT_BATCH]
            payload = [
                {
                    "listened_at": int(p.played_at.timestamp()),
                    "track_metadata": {
                        "artist_name": p.artist or "Unknown",
                        "track_name": p.title,
                        "additional_info": {
                            "duration_ms": p.duration * 1000,
                            "media_player": p.player,
                            "submission_client": "musicctl",
                        },
                    },
                }
                for p in batch
            ]
            request_json("POST", url, headers, {"listen_type": "import", "payload": payload})
        return len(plays)


HISTORY.register("listenbrainz", ListenBrainz())

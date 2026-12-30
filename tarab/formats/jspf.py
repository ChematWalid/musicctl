"""JSPF: the JSON form of XSPF (ListenBrainz playlist exports/imports)."""

from __future__ import annotations

import json
from typing import Any

from .base import FORMATS, TrackRef
from .uri import from_uri, to_uri


def _first(value: Any) -> str:
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return str(value or "")


class JSPFFormat:
    """`{"playlist": {"title": ..., "track": [...]}}`."""

    name = "jspf"
    extensions: tuple[str, ...] = (".jspf",)
    description = "JSPF (ListenBrainz)"

    def parse(self, text: str) -> list[TrackRef]:
        """Tracks in order."""
        playlist = json.loads(text).get("playlist", {})
        tracks = []
        for t in playlist.get("track", []):
            ms = t.get("duration") or 0
            tracks.append(
                TrackRef(
                    location=from_uri(_first(t.get("location"))),
                    title=str(t.get("title") or ""),
                    artist=str(t.get("creator") or ""),
                    album=str(t.get("album") or ""),
                    duration=int(ms) // 1000 if str(ms).isdigit() else 0,
                )
            )
        return tracks

    def render(self, title: str, tracks: list[TrackRef]) -> str:
        """Pretty-printed JSPF."""
        items: list[dict[str, Any]] = []
        for t in tracks:
            item: dict[str, Any] = {"title": t.title or t.label}
            if t.artist:
                item["creator"] = t.artist
            if t.album:
                item["album"] = t.album
            if t.location:
                item["location"] = [to_uri(t.location)]
            if t.duration:
                item["duration"] = t.duration * 1000
            items.append(item)
        return json.dumps({"playlist": {"title": title, "track": items}}, indent=2, ensure_ascii=False) + "\n"


FORMATS.register("jspf", JSPFFormat())

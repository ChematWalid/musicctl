"""NetEase Cloud Music: word-timed lyrics ("YRC") for many songs, line-timed LRC otherwise (unofficial API)."""

from __future__ import annotations

import re
from typing import Any

from ...core.same_song import Recording, difference
from ...sinks.http import build_url, request_json
from ..lrc import parse
from ..words import Word, WordLine
from .base import LYRIC_SOURCES, FetchedLyrics, TrackQuery

API = "https://music.163.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://music.163.com/"}
_YRC_LINE = re.compile(r"^\[(\d+),(\d+)\](.*)$")
_YRC_WORD = re.compile(r"\((\d+),(\d+),\d+\)([^(]*)")


def parse_yrc(text: str) -> list[WordLine]:
    """NetEase YRC: `[start,dur](wstart,wdur,0)word(...)...`; JSON credit lines are skipped."""
    lines = []
    for raw in text.splitlines():
        match = _YRC_LINE.match(raw.strip())
        if not match:
            continue
        start, dur = int(match.group(1)), int(match.group(2))
        words = tuple(
            Word(int(w.group(1)), w.group(3)) for w in _YRC_WORD.finditer(match.group(3)) if w.group(3)
        )
        if words:
            lines.append(WordLine(start, start + dur, words))
    return lines


def best_song(songs: list[dict[str, Any]], query: TrackQuery) -> dict[str, Any] | None:
    """The first search hit that is the song of the query."""
    wanted = Recording(query.title, (query.artist,) if query.artist else (), query.duration)
    for song in songs:
        artists = tuple(str(a.get("name", "")) for a in song.get("artists") or song.get("ar") or [])
        length = int(song.get("duration") or song.get("dt") or 0) / 1000
        if (artists or not query.artist) and not difference(
            wanted, Recording(str(song.get("name", "")), artists, length)
        ):
            return song
    return None


class NetEase:
    """Searches by artist and title, then reads YRC (words) and LRC (lines)."""

    name = "netease"
    provides_words = True

    def fetch(self, query: TrackQuery) -> FetchedLyrics:
        """Word and line timing when NetEase has the track."""
        params = [("s", f"{query.artist} {query.title}"), ("type", "1"), ("limit", "8")]
        found = request_json("GET", build_url(API, "/search/get", params), HEADERS) or {}
        song = best_song(found.get("result", {}).get("songs", []), query)
        if song is None:
            return FetchedLyrics()
        params = [("id", str(song["id"])), ("lv", "1"), ("yv", "1"), ("tv", "0"), ("rv", "0")]
        data = request_json("GET", build_url(API, "/song/lyric/v1", params), HEADERS) or {}
        yrc = str((data.get("yrc") or {}).get("lyric") or "")
        lrc = str((data.get("lrc") or {}).get("lyric") or "")
        return FetchedLyrics(lines=parse(lrc), words=parse_yrc(yrc))


LYRIC_SOURCES.register("netease", NetEase())

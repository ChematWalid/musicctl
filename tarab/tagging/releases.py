"""Finding the release (album, year, cover art) of a song in MusicBrainz."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from ..core.cleaning import version_words
from ..core.config import MusicConfig
from ..core.naming import normalize_key, strip_noise
from ..errors import MusicctlError
from ..sinks.http import build_url, request_json
from .musicbrainz import API, MIN_SCORE, USER_AGENT, MusicBrainzGenres

MAX_SECONDS_APART = 10
GIVE_UP_AFTER = 5
_TYPES = ["Album", "EP", "Single"]
_NOT_ORIGINAL = {"Compilation", "Live", "DJ-mix", "Interview", "Demo"}


@dataclass(frozen=True)
class Song:
    """What to look up; `album` ("" when unknown) picks between releases."""

    artist: str
    title: str
    duration: int = 0
    album: str = ""

    @property
    def key(self) -> str:
        """Identity in the miss caches."""
        return f"{self.artist} - {self.title}".casefold()


@dataclass(frozen=True)
class Release:
    """The release a song first came out on; `group` is the MusicBrainz release-group id."""

    album: str
    year: int
    group: str


class Releases:
    """MusicBrainz recording search, at most one request per 1.1 s."""

    def __init__(self, cfg: MusicConfig) -> None:
        self.api = str(cfg.section("tagging").get("musicbrainz_api", API))
        self._last_call = 0.0
        self._failures = 0

    def find(self, song: Song) -> Release | None:
        """
        The best release of `song`, or None when MusicBrainz does not know it.

        Raises:
            MusicctlError: If MusicBrainz cannot be reached (after 5 failures in a row, without trying).
        """
        if self._failures >= GIVE_UP_AFTER:
            raise MusicctlError("MusicBrainz is unavailable; will retry next run")
        time.sleep(max(0.0, MusicBrainzGenres.min_interval - (time.monotonic() - self._last_call)))
        query = f'recording:"{_escape(strip_noise(song.title))}" AND artist:"{_escape(song.artist)}"'
        url = build_url(self.api, "/recording", [("query", query), ("fmt", "json"), ("limit", "25")])
        try:
            data = request_json("GET", url, {"User-Agent": USER_AGENT})
        except MusicctlError:
            self._failures += 1
            raise
        finally:
            self._last_call = time.monotonic()
        self._failures = 0
        return choose_release(song, (data or {}).get("recordings") or [])


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _is_song(song: Song, recording: dict[str, Any]) -> bool:
    """Same title, artist, version (live, remix...) and length."""
    title = str(recording.get("title") or "")
    length = int(recording.get("length") or 0) / 1000
    artists = {normalize_key(str(c.get("name"))) for c in recording.get("artist-credit") or []}
    return (
        int(recording.get("score") or 0) >= MIN_SCORE
        and normalize_key(strip_noise(title)) == normalize_key(strip_noise(song.title))
        and normalize_key(song.artist) in artists
        and version_words(f"{title} {recording.get('disambiguation') or ''}") == version_words(song.title)
        and (not length or not song.duration or abs(length - song.duration) <= MAX_SECONDS_APART)
    )


def choose_release(song: Song, recordings: list[dict[str, Any]]) -> Release | None:
    """
    The release with the song's own album title, else the artist's first album, EP or single
    with it. Compilations, other artists' releases and (for studio songs) live albums do not count.
    """
    found = [r for r in recordings if _is_song(song, r)]
    ranked: list[tuple[bool, int, str, str, str]] = []
    for release in (rel for r in found for rel in r.get("releases") or []):
        group = release.get("release-group") or {}
        title, kind = str(release.get("title") or ""), group.get("primary-type")
        credits = {normalize_key(str(c.get("name"))) for c in release.get("artist-credit") or []}
        excluded = _NOT_ORIGINAL - ({"Live"} if "live" in version_words(song.title) else set())
        same_album = bool(song.album) and normalize_key(title) == normalize_key(song.album)
        original = (
            kind in _TYPES
            and release.get("status") in (None, "Official")
            and (not credits or normalize_key(song.artist) in credits)
            and not excluded & set(group.get("secondary-types") or [])
        )
        if title and group.get("id") and (same_album or original):
            rank = _TYPES.index(kind) if kind in _TYPES else len(_TYPES)
            ranked.append((not same_album, rank, release.get("date") or "9999", title, group["id"]))
    if not ranked:
        return None
    _other, _rank, date, album, group_id = min(ranked)
    dates = [str(r["first-release-date"]) for r in found if r.get("first-release-date")]
    year = min([*dates, date])[:4]
    return Release(album, int(year) if year.isdigit() and year != "9999" else 0, group_id)

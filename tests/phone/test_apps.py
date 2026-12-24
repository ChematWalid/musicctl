"""
The requests of the three apps in their own form, from the login to a song that was heard.

They are taken from the sources: Tempus 4.35.0 (`subsonic/api/*Service.java`, `MusicUtil.java`, JSON), Amperfy
(`SubsonicApi.swift`, XML) and Subtracks (`SubsonicClient.kt`, `SubsonicSource.kt`, XML).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode
from xml.etree import ElementTree

import pytest

from musicctl.core.config import MusicConfig
from musicctl.history.phone import PHONE
from musicctl.phone import PhoneServer
from tests.phone.asking import PASSWORD, USER, XML, api_of, get, running
from tests.phone.test_files import with_cover
from tests.phone.test_library import make_playlist

SOUND = bytes(range(256)) * 40
NAME = "Alpha - One.mp3"


@dataclass(frozen=True)
class Phone:
    """
    An app.

    Attributes:
        always: What it puts into every request besides the login.
        library: What it asks for, by endpoint; `{song}` and the others stand for ids.
        stream / heard: What it adds to the id when it plays a song, and when one was heard.
    """

    name: str
    suffix: str
    always: dict[str, str]
    library: tuple[tuple[str, dict[str, str]], ...]
    stream: dict[str, str]
    heard: dict[str, str]


ALL_SONGS = {"songCount": "500", "songOffset": "0", "albumCount": "0", "artistCount": "0"}
TEMPUS = Phone(
    "Tempus",
    "",
    {"v": "1.15.0", "c": "Tempus", "f": "json"},
    (
        ("getOpenSubsonicExtensions", {}),
        ("getMusicFolders", {}),
        ("getGenres", {}),
        ("getArtists", {}),
        ("getAlbumList2", {"type": "newest", "size": "20", "offset": "0"}),
        (
            "getAlbumList2",
            {"type": "byYear", "size": "20", "offset": "0", "fromYear": "2026", "toYear": "1900"},
        ),
        ("getStarred2", {}),
        ("search3", {"query": "", **ALL_SONGS, "albumOffset": "0", "artistOffset": "0"}),
        ("getPlaylists", {}),
        ("getPlaylist", {"id": "{playlist}"}),
        ("getAlbum", {"id": "{album}"}),
        ("getArtist", {"id": "{artist}"}),
        ("getSong", {"id": "{song}"}),
        ("getLyrics", {"artist": "Alpha", "title": "One"}),
        ("getLyricsBySongId", {"id": "{song}"}),
    ),
    {"maxBitRate": "320", "format": "mp3"},
    {"submission": "true"},
)
AMPERFY = Phone(
    "Amperfy",
    ".view",
    {"v": "1.16.1", "c": "Amperfy"},
    (
        ("getGenres", {}),
        ("getArtists", {}),
        ("getAlbumList2", {"type": "alphabeticalByName", "size": "500", "offset": "0"}),
        ("getAlbumList2", {"type": "recent", "size": "20", "offset": "0"}),
        ("getMusicFolders", {}),
        ("getStarred2", {}),
        (
            "search3",
            {"query": "one", "artistCount": "40", "artistOffset": "0", "albumCount": "40", **ALL_SONGS},
        ),
        ("getPlaylists", {}),
        ("getPlaylist", {"id": "{playlist}"}),
        ("getAlbum", {"id": "{album}"}),
        ("getArtist", {"id": "{artist}"}),
        ("getSong", {"id": "{song}"}),
        ("getLyricsBySongId", {"id": "{song}"}),
    ),
    {"format": "mp3"},
    {"time": "1790000000000", "submission": "true"},
)
SUBTRACKS = Phone(
    "Subtracks",
    ".view",
    {"v": "1.15.0", "c": "subtracks"},
    (
        ("getArtists", {}),
        ("getAlbumList2", {"type": "newest", "size": "500", "offset": "0"}),
        ("getAlbumList2", {"type": "alphabeticalByName", "size": "500", "offset": "0"}),
        ("search3", {"query": '""', **ALL_SONGS}),
        ("getPlaylists", {}),
        ("getPlaylist", {"id": "{playlist}"}),
        ("getAlbum", {"id": "{album}"}),
    ),
    {},
    {"submission": "true", "time": "1790000000000"},
)

type Asks = Callable[..., tuple[Any, bytes]]


@pytest.fixture
def server(cfg: MusicConfig) -> Iterator[PhoneServer]:
    """A library with an album, a cover and a playlist."""
    with_cover(cfg)
    (cfg.tracks_dir / NAME).write_bytes(SOUND)
    make_playlist(cfg, "Evening", ["Delta - Four.mp3", NAME])
    with running(api_of(cfg)) as server:
        yield server


@pytest.fixture(params=[TEMPUS, AMPERFY, SUBTRACKS], ids=lambda app: app.name)
def app(request: pytest.FixtureRequest) -> Phone:
    found: Phone = request.param
    return found


@pytest.fixture
def asks(server: PhoneServer, app: Phone) -> Asks:
    """Each request has a salt of its own, as in the apps."""
    salts = iter(range(1000))

    def ask(
        endpoint: str, query: dict[str, str], password: str = PASSWORD, **headers: str
    ) -> tuple[Any, bytes]:
        salt = f"salt{next(salts)}"
        login = {"u": USER, "s": salt, "t": hashlib.md5((password + salt).encode()).hexdigest()}
        return get(server, f"/rest/{endpoint}{app.suffix}?{urlencode(app.always | login | query)}", **headers)

    return ask


def rows(app: Phone, body: bytes, tag: str) -> list[dict[str, Any]]:
    """All with this name in an answer, which has to be one that worked."""
    if app.always.get("f") != "json":
        root = ElementTree.fromstring(body)
        assert root.get("status") == "ok", body
        return [dict(node.attrib) for node in root.iter(f"{XML}{tag}")]
    answer = json.loads(body)["subsonic-response"]
    assert answer["status"] == "ok", body
    return list(_named(answer, tag))


def _named(value: Any, tag: str) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        for key, inside in value.items():
            if key == tag and isinstance(inside, list):
                yield from (row for row in inside if isinstance(row, dict))
            yield from _named(inside, tag)
    elif isinstance(value, list):
        for inside in value:
            yield from _named(inside, tag)


def ids(app: Phone, asks: Asks) -> dict[str, str]:
    """As an app finds them: from its lists."""

    def first(endpoint: str, query: dict[str, str], tag: str) -> str:
        return str(rows(app, asks(endpoint, query)[1], tag)[0]["id"])

    songs = rows(app, asks("search3", {"query": "one", **ALL_SONGS})[1], "song")
    return {
        "song": next(str(row["id"]) for row in songs if row["title"] == "One"),
        "playlist": first("getPlaylists", {}, "playlist"),
        "album": first("getAlbumList2", {"type": "newest", "size": "500", "offset": "0"}, "album"),
        "artist": first("getArtists", {}, "artist"),
    }


def test_the_login(app: Phone, asks: Asks) -> None:
    assert rows(app, asks("ping", {})[1], "none") == []
    with pytest.raises(AssertionError, match="Wrong username"):
        rows(app, asks("ping", {}, password="wrong")[1], "none")


def test_the_library(app: Phone, asks: Asks) -> None:
    """Nothing that an app asks for on its way through the library is refused."""
    known = ids(app, asks)
    for endpoint, query in app.library:
        asked = {name: value.format(**known) if value != '""' else value for name, value in query.items()}
        rows(app, asks(endpoint, asked)[1], "none")


def test_a_playlist_has_its_songs(app: Phone, asks: Asks) -> None:
    [playlist] = rows(app, asks("getPlaylists", {})[1], "playlist")
    entries = rows(app, asks("getPlaylist", {"id": str(playlist["id"])})[1], "entry")
    assert (playlist["name"], [row["title"] for row in entries]) == ("Evening", ["Four", "One"])


def test_a_song_plays_and_counts(app: Phone, asks: Asks, cfg: MusicConfig) -> None:
    """The whole song, a jump in it, a like, and the play that is told twice."""
    song = {"id": ids(app, asks)["song"]}
    response, body = asks("stream", song | app.stream, Range="bytes=0-")
    assert (response.status, body) == (206, SOUND)
    response, body = asks("stream", song | app.stream, Range="bytes=5000-")
    assert (response.status, body) == (206, SOUND[5000:])
    assert asks("download", song)[1] == SOUND
    rows(app, asks("star", song)[1], "none")
    rows(app, asks("scrobble", song | app.heard | {"submission": "false"})[1], "none")
    for _ in range(2):
        rows(app, asks("scrobble", song | app.heard)[1], "none")
    assert [play.title for play in PHONE.plays(cfg)] == ["One"]
    assert [row["title"] for row in rows(app, asks("getStarred2", {})[1], "song")] == ["One"]


def test_a_cover_is_a_picture(app: Phone, asks: Asks) -> None:
    [row] = [
        r for r in rows(app, asks("search3", {"query": "kay", **ALL_SONGS})[1], "song") if "coverArt" in r
    ]
    response, _body = asks("getCoverArt", {"id": str(row["coverArt"]), "size": "300"})
    assert response.headers["Content-Type"] == "image/png"

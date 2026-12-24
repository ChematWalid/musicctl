"""Songs, covers and lyrics on their way to the phone."""

from __future__ import annotations

import http.client
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from mutagen.id3 import APIC, ID3, USLT

from musicctl.core.config import MusicConfig
from musicctl.phone import PhoneServer, attachment, library
from musicctl.phone.ids import song_id
from musicctl.phone.ranges import NoSuchPartError, part_of
from tests.conftest import on_linux
from tests.phone.asking import XML, api_of, ask, ask_xml, get, running, target
from tests.test_collections import add_song

SONG = "Alpha - One.mp3"
PNG = b"\x89PNG\r\n\x1a\n" + b"picture" * 100
LRC = "[00:01.50]First\n[00:03.00]Second"


@pytest.fixture
def content(cfg: MusicConfig) -> bytes:
    """What is in `SONG`: more than one part of it, and no byte like its neighbours."""
    data = os.urandom(attachment.PART_BYTES * 2 + 1000)
    (cfg.tracks_dir / SONG).write_bytes(data)
    return data


@pytest.fixture
def server(cfg: MusicConfig, content: bytes) -> Iterator[PhoneServer]:
    with running(api_of(cfg)) as server:
        yield server


STREAM = target("stream", id=song_id(SONG), format="opus", maxBitRate=96)


@pytest.mark.parametrize("endpoint", ["stream", "stream.view", "download"])
def test_a_song_goes_out_as_it_is(server: PhoneServer, content: bytes, endpoint: str) -> None:
    """Whatever format is asked for."""
    response, body = get(server, target(endpoint, id=song_id(SONG), format="opus", maxBitRate=96))
    assert (response.status, body == content) == (200, True)
    assert response.headers["Content-Type"] == "audio/mpeg"
    assert response.headers["Accept-Ranges"] == "bytes"


@pytest.mark.parametrize(("start", "stop"), [(0, 1), (0, 100), (1000, 300_000), (524_000, 525_288)])
def test_an_app_can_jump_in_a_song(server: PhoneServer, content: bytes, start: int, stop: int) -> None:
    response, body = get(server, STREAM, Range=f"bytes={start}-{stop - 1}")
    assert (response.status, body == content[start:stop]) == (206, True)
    assert response.headers["Content-Range"] == f"bytes {start}-{stop - 1}/{len(content)}"
    response, body = get(server, STREAM, Range=f"bytes={start}-")
    assert (response.status, body == content[start:]) == (206, True)


def test_one_connection_gives_part_after_part(server: PhoneServer, content: bytes) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    found = b""
    for start in range(0, len(content), 100_000):
        connection.request("GET", STREAM, headers={"Range": f"bytes={start}-{start + 99_999}"})
        found += connection.getresponse().read()
    connection.close()
    assert found == content


def test_there_is_nothing_behind_the_end(server: PhoneServer, content: bytes) -> None:
    response, body = get(server, STREAM, Range=f"bytes={len(content)}-")
    assert (response.status, body) == (416, b"")
    assert response.headers["Content-Range"] == f"bytes */{len(content)}"


def test_a_part_of_an_older_file_is_not_mixed_with_the_new_one(server: PhoneServer, content: bytes) -> None:
    tag = get(server, STREAM)[0].headers["ETag"]
    assert get(server, STREAM, Range="bytes=5-", If_Range=tag)[0].status == 206
    response, body = get(server, STREAM, Range="bytes=5-", If_Range='"older"')
    assert (response.status, body == content) == (200, True)


def test_a_song_that_is_replaced_meanwhile_ends(cfg: MusicConfig, content: bytes) -> None:
    file = attachment.attach(cfg.tracks_dir, SONG, "audio/mpeg")
    parts = file.parts(0, file.size)
    assert next(parts) == content[: attachment.PART_BYTES]
    other = cfg.tracks_dir / "other"
    other.write_bytes(b"x" * len(content) + b"y")
    other.replace(cfg.tracks_dir / SONG)
    with pytest.raises(attachment.FileChangedError):
        next(parts)


@pytest.mark.parametrize(
    ("header", "part"),
    [
        ("", None),
        ("bytes=0-", (0, 100)),
        ("bytes=10-19", (10, 20)),
        ("bytes=90-500", (90, 100)),
        ("bytes=-10", (90, 100)),
        ("bytes=-500", (0, 100)),
        ("bytes=-", None),
        ("bytes=20-10", None),
        ("bytes=0-1,5-6", None),
        ("bytes=٣-", None),
        ("bytes=" + "9" * 5000 + "-", None),
        ("songs=1-2", None),
    ],
)
def test_the_parts_that_can_be_asked_for(header: str, part: tuple[int, int] | None) -> None:
    assert part_of(header, 100) == part


@pytest.mark.parametrize("header", ["bytes=100-", "bytes=100-200", "bytes=-0"])
def test_parts_that_there_are_not(header: str) -> None:
    with pytest.raises(NoSuchPartError):
        part_of(header, 100)


@on_linux("Windows lets only some users make symbolic links")
@pytest.mark.parametrize("late", [False, True])
def test_a_link_out_of_the_library_is_not_followed(
    cfg: MusicConfig, sandbox: Path, monkeypatch: pytest.MonkeyPatch, late: bool
) -> None:
    """Neither one that was there at the start, nor one that took the place of a song just now."""
    monkeypatch.setattr(library, "LOOK_SECONDS", 1000.0)
    secret, song = sandbox / "secret.mp3", cfg.tracks_dir / SONG
    secret.write_bytes(b"secret")
    api = api_of(cfg)
    if late:
        assert ask(api, "getSong", id=song_id(SONG))["status"] == "ok"
    song.unlink()
    song.symlink_to(secret)
    for endpoint in ("stream", "download"):
        assert ask(api, endpoint, id=song_id(SONG))["error"]["code"] == 70
    assert "secret" not in str(ask(api, "getLyricsBySongId", id=song_id(SONG)))
    if not late:
        titles = [s["title"] for s in ask(api, "search3", query="")["searchResult3"]["song"]]
        assert titles == ["Two", "Four", "Three"], "it is not even offered"


@on_linux("Windows lets only some users make symbolic links")
def test_a_link_inside_of_the_library_is_a_song(cfg: MusicConfig, content: bytes) -> None:
    (cfg.tracks_dir / "Link - One.mp3").symlink_to(SONG)
    with running(api_of(cfg)) as server:
        assert get(server, target("stream", id=song_id("Link - One.mp3")))[1] == content


def test_a_library_that_is_a_link_itself_can_be_played(cfg: MusicConfig, content: bytes) -> None:
    assert not attachment.leads_out(cfg.tracks_dir, cfg.tracks_dir / SONG)
    assert attachment.leads_out(cfg.tracks_dir, cfg.tracks_dir / "gone.mp3")
    assert attachment.leads_out(cfg.tracks_dir, cfg.tracks_dir / ".." / "config.toml")


def with_cover(cfg: MusicConfig) -> str:
    name = add_song(cfg, "Pictured", "Kay", album="Gallery")
    tags = ID3(cfg.tracks_dir / name)
    tags.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=PNG))
    tags.save()
    return name


def test_a_cover_is_found_by_whatever_has_it(cfg: MusicConfig) -> None:
    with_cover(cfg)
    api = api_of(cfg)
    found = ask(api, "search3", query="kay")["searchResult3"]
    [song], [artist] = found["song"], found["artist"]
    with running(api) as server:
        for ident in (song["id"], song["coverArt"], song["albumId"], artist["id"], artist["coverArt"]):
            response, body = get(server, target("getCoverArt", id=ident, size=300))
            assert (response.headers["Content-Type"], body) == ("image/png", PNG)


def test_a_song_without_a_cover_has_none(cfg: MusicConfig) -> None:
    api = api_of(cfg)
    assert "coverArt" not in ask(api, "getSong", id=song_id(SONG))["song"]
    assert ask(api, "getCoverArt", id=song_id(SONG))["error"]["code"] == 70


def test_lyrics_have_the_time_of_each_line(cfg: MusicConfig) -> None:
    (cfg.tracks_dir / "Alpha - One.lrc").write_text(LRC, encoding="utf-8")
    api = api_of(cfg)
    [lyrics] = ask(api, "getLyricsBySongId", id=song_id(SONG))["lyricsList"]["structuredLyrics"]
    assert lyrics["synced"] is True
    assert lyrics["line"] == [{"start": 1500, "value": "First"}, {"start": 3000, "value": "Second"}]
    lines = ask_xml(api, "getLyricsBySongId", id=song_id(SONG)).iter(f"{XML}line")
    assert [(line.get("start"), line.text) for line in lines] == [("1500", "First"), ("3000", "Second")]
    plain = ask(api, "getLyrics", artist="ALPHA", title="one")["lyrics"]
    assert plain == {"artist": "Alpha", "title": "One", "value": "First\nSecond"}


def test_lyrics_without_times_are_lines_without_one(cfg: MusicConfig) -> None:
    name = add_song(cfg, "Sung", "Kay")
    tags = ID3(cfg.tracks_dir / name)
    tags.add(USLT(encoding=3, lang="eng", desc="", text="La\nLe"))
    tags.save()
    [lyrics] = ask(api_of(cfg), "getLyricsBySongId", id=song_id(name))["lyricsList"]["structuredLyrics"]
    assert (lyrics["synced"], lyrics["line"]) == (False, [{"value": "La"}, {"value": "Le"}])


def test_a_song_without_lyrics_has_none(cfg: MusicConfig) -> None:
    api = api_of(cfg)
    assert ask(api, "getLyricsBySongId", id=song_id(SONG))["lyricsList"] == {"structuredLyrics": []}
    for asked in ({"artist": "Alpha", "title": "One"}, {"title": "Nobody"}, {}):
        assert ask(api, "getLyrics", **asked)["lyrics"] == {}

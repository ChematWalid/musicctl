"""What apps read of the library: its songs, albums, artists, playlists, and the search."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.phone import Api, library
from tests.phone.asking import USER, XML, api_of, ask, ask_xml
from tests.test_collections import add_song
from tests.test_collections import songs as songs

type Row = dict[str, Any]


@pytest.fixture
def api(songs: MusicConfig) -> Api:
    return api_of(songs)


def titles(rows: list[Row]) -> list[str]:
    return [row["title"] for row in rows]


def names(rows: list[Row]) -> list[str]:
    return [row["name"] for row in rows]


def albums(api: Api, **params: Any) -> list[Row]:
    found: list[Row] = ask(api, "getAlbumList2", **params)["albumList2"]["album"]
    return found


def search(api: Api, query: str, **params: Any) -> Row:
    found: Row = ask(api, "search3", query=query, **params)["searchResult3"]
    return found


def make_playlist(cfg: MusicConfig, name: str, files: list[str]) -> None:
    store = open_app(cfg).store
    paths = [cfg.tracks_dir / file for file in files]
    text = "#EXTM3U\n" + "".join(f"#EXTINF:9,{p.stem}\n{store.entry_for_path(p)}\n" for p in paths)
    store.index_path(name).write_text(text, encoding="utf-8")


def test_artists_stand_under_their_letter(api: Api) -> None:
    index = ask(api, "getArtists")["artists"]["index"]
    assert [(letter["name"], names(letter["artist"])) for letter in index] == [
        ("J", ["Juno Reed"]),
        ("K", ["Kay"]),
        ("M", ["Milo"]),
    ]
    root = ask_xml(api, "getArtists")
    assert [a.get("name") for a in root.iter(f"{XML}artist")] == ["Juno Reed", "Kay", "Milo"]


def test_every_id_leads_to_what_it_names(api: Api) -> None:
    [letter, *_] = ask(api, "getArtists")["artists"]["index"]
    artist = ask(api, "getArtist", id=letter["artist"][0]["id"])["artist"]
    assert names(artist["album"]) == ["Harbour", "Attic", "Hits"]
    album = ask(api, "getAlbum", id=artist["album"][0]["id"])["album"]
    assert (album["songCount"], album["year"], titles(album["song"])) == (2, 1995, ["First", "Second"])
    assert album["artistId"] == artist["id"]
    song = ask(api, "getSong", id=album["song"][0]["id"])["song"]
    assert song == album["song"][0]
    assert (song["albumId"], song["artistId"], song["track"]) == (album["id"], artist["id"], 1)
    assert (song["contentType"], song["suffix"], song["isDir"]) == ("audio/mpeg", "mp3", False)


def test_nothing_says_where_the_library_is(api: Api, songs: MusicConfig) -> None:
    everything = str(search(api, "")) + str(albums(api, type="newest"))
    assert songs.tracks_dir.name not in everything and ".mp3" not in everything


def test_ids_are_the_same_after_a_new_start(api: Api, songs: MusicConfig) -> None:
    before = [song["id"] for song in search(api, "", songCount=100)["song"]]
    assert before == [song["id"] for song in search(api_of(songs), "", songCount=100)["song"]]
    assert len(set(before)) == 7


@pytest.mark.parametrize(
    "ident", ["", "s", "../../config.toml", "00.mp3", "s" + "0" * 20, "%00", "C:\\x", "s" * 5000]
)
@pytest.mark.parametrize("endpoint", ["getSong", "getAlbum", "getArtist", "getPlaylist"])
def test_an_id_that_is_not_known_leads_nowhere(api: Api, endpoint: str, ident: str) -> None:
    assert ask(api, endpoint, id=ident)["error"]["code"] == (70 if ident else 10)


def test_albums_come_in_the_order_that_was_asked_for(api: Api) -> None:
    assert names(albums(api, type="alphabeticalByName")) == ["Attic", "Harbour", "Hits", "Hits"]
    assert names(albums(api, type="alphabeticalByName", size=2, offset=1)) == ["Harbour", "Hits"]
    assert names(albums(api, type="alphabeticalByName", size=9, offset=9)) == []
    assert names(albums(api, type="byYear", fromYear=1990, toYear=1999)) == ["Attic", "Harbour"]
    assert names(albums(api, type="byYear", fromYear=1999, toYear=1990)) == ["Harbour", "Attic"]
    assert len(albums(api, type="random")) == len(albums(api, type="newest")) == 4
    assert albums(api, type="frequent") == albums(api, type="starred") == []
    assert ask(api, "getAlbumList2", type="loudest")["error"]["code"] == 10


def test_an_album_of_several_artists_has_no_artist_to_open(api: Api) -> None:
    [hits] = [album for album in albums(api, type="newest") if album.get("artist") == "Various Artists"]
    assert "artistId" not in hits


def test_a_genre_has_its_songs_and_albums(songs: MusicConfig) -> None:
    add_song(songs, "Loud", "Kay", album="Noise", genre="Rock")
    add_song(songs, "Louder", "Kay", genre="Rock")
    api = api_of(songs)
    assert ask(api, "getGenres")["genres"]["genre"] == [{"value": "Rock", "songCount": 2, "albumCount": 1}]
    assert ask_xml(api, "getGenres").findtext(f"{XML}genres/{XML}genre") == "Rock"
    assert titles(ask(api, "getSongsByGenre", genre="rock")["songsByGenre"]["song"]) == ["Loud", "Louder"]
    assert len(ask(api, "getRandomSongs", genre="Rock", size=9)["randomSongs"]["song"]) == 2
    assert names(albums(api, type="byGenre", genre="Rock")) == ["Noise"]


@pytest.mark.parametrize("nothing", ["", '""', "''"])
def test_asking_for_nothing_gives_everything_page_by_page(api: Api, nothing: str) -> None:
    pages = [search(api, nothing, songCount=3, songOffset=offset)["song"] for offset in (0, 3, 6, 9)]
    assert [len(page) for page in pages] == [3, 3, 1, 0]
    assert len({song["id"] for page in pages for song in page}) == 7


def test_a_search_finds_songs_albums_and_artists(api: Api) -> None:
    found = search(api, "juno")
    assert names(found["artist"]) == ["Juno Reed"] and names(found["album"]) == ["Attic", "Harbour"]
    assert len(found["song"]) == 5
    assert search(api, "juno", songCount=0, artistCount=0, albumCount=0) == {
        "artist": [],
        "album": [],
        "song": [],
    }
    assert search(api, "nobody has this")["song"] == []


def test_playlists_have_their_songs_in_order(songs: MusicConfig) -> None:
    make_playlist(songs, "Évening", ["02.mp3", "00.mp3", "gone.mp3", "02.mp3"])
    make_playlist(songs, "Empty", [])
    api = api_of(songs)
    empty, evening = ask(api, "getPlaylists")["playlists"]["playlist"]
    assert (empty["name"], empty["songCount"], evening["owner"]) == ("Empty", 0, USER)
    playlist = ask(api, "getPlaylist", id=evening["id"])["playlist"]
    assert (playlist["name"], playlist["songCount"]) == ("Évening", 3), "what is gone is not counted"
    assert titles(playlist["entry"]) == ["Loose", "Second", "Loose"]
    entries = ask_xml(api, "getPlaylist", id=evening["id"]).findall(f"{XML}playlist/{XML}entry")
    assert [entry.get("title") for entry in entries] == ["Loose", "Second", "Loose"]


@pytest.mark.parametrize("endpoint", ["createPlaylist", "updatePlaylist", "deletePlaylist"])
def test_a_playlist_cannot_be_changed(songs: MusicConfig, endpoint: str) -> None:
    make_playlist(songs, "Mix", ["00.mp3"])
    api = api_of(songs)
    [mix] = ask(api, "getPlaylists")["playlists"]["playlist"]
    before = {path: path.read_bytes() for path in songs.playlists_dir.iterdir()}
    refused = ask(api, endpoint, id=mix["id"], playlistId=mix["id"], name="Other", songIndexToRemove=0)
    assert refused["error"]["code"] == 50
    assert before == {path: path.read_bytes() for path in songs.playlists_dir.iterdir()}


def test_a_liked_song_has_a_star(songs: MusicConfig, sandbox: Path) -> None:
    config = str(sandbox / "config.toml")
    assert main(["-c", config, "-q", "like", "02.mp3"]) == 0
    starred = [song["title"] for song in search(api_of(songs), "")["song"] if "starred" in song]
    assert starred == ["Loose"]


def test_a_change_is_seen_without_a_new_start(songs: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    api = api_of(songs)
    assert len(search(api, "")["song"]) == 7
    add_song(songs, "New", "Kay")
    assert len(search(api, "")["song"]) == 7, "it does not look at the folder for every request"
    monkeypatch.setattr(library, "LOOK_SECONDS", 0.0)
    assert len(search(api, "")["song"]) == 8
    (songs.tracks_dir / "00.mp3").unlink()
    assert len(search(api, "")["song"]) == 7


def test_an_empty_library_is_no_fault(cfg: MusicConfig) -> None:
    for path in cfg.tracks_dir.iterdir():
        path.unlink()
    api = api_of(cfg)
    assert search(api, "") == {"artist": [], "album": [], "song": []}
    for endpoint in ("getArtists", "getGenres", "getPlaylists", "getMusicFolders", "getRandomSongs"):
        assert ask(api, endpoint)["status"] == ask_xml(api, endpoint).get("status") == "ok"

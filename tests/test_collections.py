"""Artists and albums: whose songs they are, and what the commands and the pipelines give for them."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.models import PlaylistEntry
from musicctl.query.base import Run
from musicctl.query.evaluator import execute
from musicctl.services.place import Source
from musicctl.smart.tags import read_tags

type Call = Callable[..., Any]


def add_song(cfg: MusicConfig, title: str, artist: str | list[str] = "", **tags: str) -> str:
    """A file named by number, so that only the tags tell what it is."""
    path = cfg.tracks_dir / f"{len(list(cfg.tracks_dir.iterdir())):02d}.mp3"
    path.write_bytes(b"")
    ID3().save(path)
    audio = EasyID3(path)
    audio.update({"title": title, **({"artist": artist} if artist else {}), **tags})
    audio.save()
    return path.name


@pytest.fixture
def songs(cfg: MusicConfig) -> MusicConfig:
    for path in cfg.tracks_dir.iterdir():
        path.unlink()
    add_song(cfg, "Second", "Juno Reed", album="Harbour", tracknumber="2/9", date="1995")
    add_song(cfg, "First", "Juno Reed", album="Harbour", tracknumber="1/9", date="1995")
    add_song(cfg, "Loose", "JUNO  REED")
    add_song(cfg, "Early", "Juno Réed", album="Attic", date="1990")
    add_song(
        cfg, "Guest", ["Milo", "Juno Reed"], album="Hits", albumartist="Various Artists", tracknumber="2"
    )
    add_song(cfg, "Other", "Kay", album="Hits", albumartist="Various Artists", tracknumber="1")
    add_song(cfg, "Mine", "Kay", album="Hits")
    return cfg


@pytest.fixture
def call(cfg: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Call:
    def call(*args: str, code: int = 0) -> Any:
        assert main(["-c", str(sandbox / "config.toml"), "--json", *args]) == code
        out = json.loads(capsys.readouterr().out)
        return out["data"] if code == 0 else out["error"]["message"]

    return call


def titles(rows: list[dict[str, Any]]) -> list[str]:
    return [row["title"] for row in rows]


def test_an_artist_has_all_songs_whatever_the_spelling(songs: MusicConfig, call: Call) -> None:
    page = call("artist", "juno", "REED")
    assert titles(page["songs"]) == ["Early", "First", "Second", "Guest", "Loose"]
    assert (page["name"], page["tracks"], page["plays"]) == ("Juno Reed", 5, 0)
    assert [(a["name"], a["artist"], a["year"]) for a in page["albums"]] == [
        ("Harbour", "Juno Reed", 1995),
        ("Attic", "Juno Réed", 1990),
        ("Hits", "Various Artists", None),
    ]
    assert page["most_played"] == [] and page["playlists"] == []


def test_a_compilation_stays_together_and_equal_titles_apart(songs: MusicConfig, call: Call) -> None:
    hits = [(a["artist"], a["tracks"]) for a in call("albums") if a["name"] == "Hits"]
    assert hits == [("Various Artists", 2), ("Kay", 1)]
    assert titles(call("album", "hits", "--artist", "various artists")["songs"]) == ["Other", "Guest"]
    assert titles(call("album", "Hits", "--artist", "Kay")["songs"]) == ["Mine"]
    assert "'Kay', 'Various Artists'" in call("album", "Hits", code=2)
    assert titles(call("artist", "Various Artists")["songs"]) == ["Other", "Guest"], (
        "its name leads somewhere"
    )


def test_songs_without_tags_have_no_album_and_no_page(songs: MusicConfig, call: Call) -> None:
    add_song(songs, "Nothing")
    assert "" not in [a["name"] for a in call("albums")] and "" not in [a["name"] for a in call("artists")]
    assert "no album" in call("album", " ", code=2) and "no song" in call("artist", " ", code=2)


@pytest.mark.parametrize("name", ['The "Quotes"', "AC/DC", "Earth, Wind & Fire", "فَيروز", "O'Neil | x"])
def test_any_name_leads_to_its_page(songs: MusicConfig, call: Call, name: str) -> None:
    file = add_song(songs, "T", name, album=name)
    assert name in [a["name"] for a in call("artists")]
    assert [s["file"] for s in call("artist", name)["songs"]] == [file]
    quoted = json.dumps(name, ensure_ascii=False)
    for stage in (f"artist {quoted}", f"album --artist {quoted} -- {quoted}"):
        run = Run(open_app(songs), refresh=False)
        assert [t.filename for t in execute(stage, run)] == [file]
        assert (run.source.kind, run.source.name) == (stage.partition(" ")[0], name)
        assert run.source.artist == (name if stage.startswith("album") else None)


def test_several_artists_are_one_link_each_and_a_band_is_whole(cfg: MusicConfig) -> None:
    for artist, names in [
        (["A", "B"], ("A", "B")),
        ("A/B", ("A", "B")),
        ("A & B", ("A & B",)),
        ("A feat. B", ("A feat. B",)),
        ("", ()),
    ]:
        file = add_song(cfg, "T", artist)
        assert read_tags(cfg.tracks_dir / file).artists == names


def test_a_part_of_a_text_with_commas_finds_its_songs(songs: MusicConfig, call: Call) -> None:
    add_song(songs, "Duet", "Lee, Ann")
    assert titles(call("artist", "Ann")["songs"]) == ["Duet"], "statistics call each part an artist"
    assert "Ann" not in [a["name"] for a in call("artists")]


def test_lists_are_sorted_with_the_unknown_last(songs: MusicConfig, call: Call) -> None:
    def names(*args: str) -> list[str]:
        return [row["name"] for row in call(*args)]

    assert names("artists", "--sort", "tracks") == ["Juno Reed", "Kay", "Milo"]
    assert names("artists", "--reverse") == ["Milo", "Kay", "Juno Reed"]
    assert names("albums", "--sort", "year")[:2] == ["Attic", "Harbour"]
    assert names("albums", "--sort", "year", "--reverse")[:2] == ["Harbour", "Attic"]


def test_a_page_names_the_playlists(songs: MusicConfig, call: Call) -> None:
    file = call("album", "Attic")["songs"][0]["file"]
    open_app(songs).store.save("Mix", [PlaylistEntry(1, "x", f"../Tracks/{file}")])
    assert call("album", "Attic")["playlists"] == call("artist", "Juno Reed")["playlists"] == ["Mix"]
    assert call("artist", "Kay")["playlists"] == []


def test_people_get_lines(songs: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "artist", "Juno Reed"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(
        "Juno Reed: 5 songs, 0 min, 0 plays\nAlbums:\n  Juno Reed - Harbour (1995): 2 songs"
    )
    assert "   1. " in out


def test_an_album_that_plays_is_known_by_its_artist(songs: MusicConfig) -> None:
    """The tags have no album artist."""
    add_song(songs, "First", "Juno", album="The LP")
    for stage in ('album "the lp"', 'album --artist JUNO "The LP" | limit 1'):
        run = Run(open_app(songs), refresh=False)
        execute(stage, run)
        assert run.source == Source("album", "The LP", "Juno"), "as its page is called"

"""The one search: typing mistakes, Arabic, groups, places to look in, and how fast it is."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import replace
from typing import Any

import pytest

from musicctl.app import App, open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.models import TrackResult
from musicctl.core.naming import fold
from musicctl.core.spelling import corrections
from musicctl.ops.edit import add_track
from musicctl.query.base import STAGES, Run
from musicctl.query.evaluator import execute
from musicctl.query.playing import source_of
from musicctl.search import marks
from musicctl.services.finding import find_all, find_songs
from musicctl.services.place import Source
from musicctl.smart.tags import TagCache, Tags
from musicctl.smart.warm import WarmContext

SONGS = {
    "Amber Kettle - Rain": Tags("Amber Kettle", "Rain", "Jazz", 2001, album="Tea Time", duration=100),
    "The Sparrows - Kettle": Tags("The Sparrows", "Kettle", "Rock", 2010, album="Kitchen", duration=100),
    "The Sparrows - Black Kettle Blues": Tags(
        "The Sparrows", "Black Kettle Blues", "Rock", 2012, album="Kitchen", duration=100
    ),
    "فرقة - أغنية": Tags("فرقة", "أغنية", "Pop", 1998, album="", duration=100),
    "Delta - Four": Tags("Delta", "Four", "Jazz", 1999, album="", duration=100),
}


@pytest.fixture
def lib(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> MusicConfig:
    """Songs with tags, one with lyrics, in two playlists."""
    for path in cfg.tracks_dir.iterdir():
        path.unlink()
    for name in SONGS:
        (cfg.tracks_dir / f"{name}.mp3").write_bytes(b"x")
    (cfg.tracks_dir / "Delta - Four.lrc").write_text("[00:01.00]Nothing here\n[00:02.00]Put the Kéttle on\n")
    read = {f"{name}.mp3": tags for name, tags in SONGS.items()}
    monkeypatch.setattr("musicctl.smart.tags.read_tags", lambda path: replace(read[path.name], mtime=1.0))
    store = open_app(cfg).store
    for playlist, name in (("Kettle Mix", "Delta - Four"), ("Gym", "The Sparrows - Kettle")):
        add_track(store, playlist, TrackResult(cfg.tracks_dir / f"{name}.mp3", name, 100), pin=False)
    return cfg


def search(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], *args: str) -> dict[str, Any]:
    capsys.readouterr()
    main(["-c", str(cfg.path), "--json", "search", *args])
    found: dict[str, Any] = json.loads(capsys.readouterr().out)
    return found


def app(cfg: MusicConfig) -> App:
    return open_app(cfg)


def titles(cfg: MusicConfig, query: str) -> list[str]:
    return [hit.song.title for hit in find_songs(app(cfg).context(), query, 20).found.hits]


def corrected(cfg: MusicConfig, query: str) -> str:
    return find_songs(app(cfg).context(), query, 20).corrected


def test_a_song_that_is_called_so_comes_first_and_lyrics_come_last(lib: MusicConfig) -> None:
    found = find_songs(app(lib).context(), "kettle", 20).found
    assert [hit.song.title for hit in found.hits] == ["Kettle", "Black Kettle Blues", "Rain", "Four"]
    assert [hit.sung for hit in found.hits] == [False, False, False, True]
    assert (found.tagged, found.sung) == (3, 1)
    assert found.hits[-1].line == "Put the Kéttle on"
    assert found.hits[-1].marks == [(8, 14)]


@pytest.mark.parametrize(
    ("typed", "meant"),
    [("ketle", "kettle"), ("blakc kettle", "black kettle"), ("sparows blakc", "sparrows black")],
)
def test_a_typing_mistake_is_forgiven(lib: MusicConfig, typed: str, meant: str) -> None:
    assert corrected(lib, typed) == meant
    assert titles(lib, typed) == titles(lib, meant) != []


def test_nothing_is_corrected_when_there_are_results_or_nothing_alike(lib: MusicConfig) -> None:
    """The beginning of a word is no mistake, as while typing."""
    assert corrected(lib, "kettl") == ""
    assert titles(lib, "kettl") != []
    for unrelated in ("xqzt", "kx", "1997", "kettle xqzt", '"', "* - ()"):
        assert (titles(lib, unrelated), corrected(lib, unrelated)) == ([], "")


def test_words_in_any_order_and_signs_that_mean_something_elsewhere(lib: MusicConfig) -> None:
    assert titles(lib, "blues black") == ["Black Kettle Blues"]
    assert titles(lib, "black* -blues") == ["Black Kettle Blues"]
    assert titles(lib, '"kettle blues"') == ["Black Kettle Blues"]


def test_arabic_is_found_however_it_is_written(lib: MusicConfig) -> None:
    assert titles(lib, "اغنيه") == titles(lib, "أُغْنِيَة") == ["أغنية"]
    assert fold("مُوسِيقَى") == fold("موسيقي") == fold("موســيقى")


def test_the_common_word_wins_of_two_that_are_equally_alike() -> None:
    assert next(corrections("kettlo", {"kettls": 1, "kettle": 9})) == "kettle"


def test_marks_are_on_whole_words_and_the_beginning_of_the_last() -> None:
    assert marks("On and on, ONWARD", ["on"]) == [(0, 2), (7, 9), (11, 17)]
    assert marks("On and on, ONWARD", ["on", "and"]) == [(0, 2), (3, 6), (7, 9)]
    assert marks("", ["on"]) == marks("On", []) == []


def test_groups_begin_with_the_best_result(lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    found = search(lib, capsys, "--group", "kettle")
    assert [(g["kind"], g["total"]) for g in found["data"]] == [
        ("songs", 3),
        ("playlists", 1),
        ("artists", 1),
        ("albums", 1),
        ("lyrics", 1),
    ]
    assert found["data"][0]["items"][0]["title"] == "Kettle"
    best = search(lib, capsys, "--group", "the sparrows")["data"][0]
    assert best["items"] == [
        {"name": "The Sparrows", "artist": "", "year": None, "tracks": 2, "file": best["items"][0]["file"]}
    ]
    [album] = [g for g in search(lib, capsys, "--group", "sparrows kitchen")["data"] if g["kind"] == "albums"]
    assert [(a["name"], a["artist"], a["year"], a["tracks"]) for a in album["items"]] == [
        ("Kitchen", "The Sparrows", 2012, 2)
    ]


def test_a_mistyped_playlist_is_found_in_groups(lib: MusicConfig) -> None:
    results = find_all(app(lib).context(), "gyym", 5)
    assert results.corrected == "gym"
    assert [group.kind for group in results.found] == ["playlists"]


def test_the_limit_keeps_the_number_of_all(lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    found = search(lib, capsys, "--limit", "1", "kettle")
    assert ([row["title"] for row in found["data"]], found["meta"]["total"]) == (["Kettle"], 4)
    groups = search(lib, capsys, "--limit", "1", "--group", "kettle")["data"]
    assert next((g["kind"], g["total"], len(g["items"])) for g in groups) == ("songs", 3, 1)
    assert [g["kind"] for g in groups][-1] == "lyrics"


def test_searching_in_a_playlist_and_with_a_filter(
    lib: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    def found(*args: str) -> list[str]:
        return [row["title"] for row in search(lib, capsys, *args)["data"] or []]

    assert found("--in", "gym", "kettle") == ["Kettle"]
    assert found("--in", "gym", "ketle") == ["Kettle"]
    assert found("--where", "jazz", "kettle") == ["Rain", "Four"]
    assert found("--in", "gym", "--where", "jazz", "kettle") == []
    groups = search(lib, capsys, "--group", "--where", "jazz", "kettle")["data"]
    assert [(g["kind"], g["total"]) for g in groups] == [("songs", 1), ("lyrics", 1)]
    assert [t.filename for t in execute("search --in gym kettle", Run(app(lib)))] == [
        "The Sparrows - Kettle.mp3"
    ]


@pytest.mark.parametrize(
    "args",
    [["-w", "plays>"], ["-l", "0"], ["--in", "No"]],
)
def test_options_that_make_no_sense_are_refused(
    lib: MusicConfig, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    assert search(lib, capsys, *args, "kettle")["error"]["exit_code"] == 2


def test_what_plays_from_a_search_in_a_playlist_is_the_playlist(lib: MusicConfig) -> None:
    run = Run(app(lib))
    parser = STAGES.get("search").configure
    options = argparse.ArgumentParser()
    assert parser is not None
    parser(options)
    assert source_of("search", options.parse_args(["--in", "gym", "x"]), run.store) == Source(
        "playlist", "Gym"
    )
    assert source_of("search", options.parse_args(["x", "y"]), run.store) == Source("search", "x y")


def test_the_result_tells_what_was_searched_instead(
    lib: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert search(lib, capsys, "ketle")["meta"]["corrected"] == "kettle"
    assert "corrected" not in search(lib, capsys, "kettle")["meta"]
    nothing = search(lib, capsys, "xqzt")
    assert (nothing["ok"], nothing["meta"]["warnings"]) == (False, ['No results for "xqzt".'])
    main(["-c", str(lib.path), "search", "ketle"])
    said = capsys.readouterr()
    assert 'No results for "ketle". Showing "kettle".' in said.err
    assert said.out.splitlines()[0] == "   1. The Sparrows - Kettle"


def test_ten_thousand_songs_are_searched_while_typing(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bound is generous, as the tests run on busy machines; it is about 0.02 s."""
    many = {
        f"Band {i % 900} - Song{i} number.mp3": Tags(f"Band {i % 900}", f"Song{i}", mtime=1.0)
        for i in range(10_000)
    }
    monkeypatch.setattr(TagCache, "scan", lambda self, tracks_dir, progress: many)
    monkeypatch.setattr("musicctl.search._stamps", lambda folder, names: dict.fromkeys(names, "1"))
    warm = replace(app(cfg), warm=WarmContext())
    ctx = warm.context()
    for query in ("son", "badn", "song777"):
        start = time.process_time()
        assert find_all(ctx, query, 5).found
        assert time.process_time() - start < 1

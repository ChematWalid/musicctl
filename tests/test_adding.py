"""Where songs go that are added to a playlist: `[library] add_to`, whatever the way to add them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarab.core.adding import position_for_new
from tarab.core.config import MusicConfig
from tarab.core.manifest import pin_track
from tarab.errors import SettingError
from tests.test_playlist_command import A, B, C, D, write
from tests.test_regressions import cli, extend
from tests.test_sync_engine import FakeSource, files, remote, run

LABELS = [name.removesuffix(".mp3") for name in (A, B, C, D)]
ROWS = [{"query": label} for label in LABELS[2:]]
WAYS = {
    "add": ["add", "-p", "Mix", "--from-playlist", "New"],
    "stage": ["query", "--", "list New | add Mix"],
    "merge": ["merge", "New", "-p", "Mix", "--no-dupes"],
    "batch": ["batch", "{rows}", "-p", "Mix"],
    "move": ["playlist", "move", "--into=Mix", "--", "New", "1", "2"],
    "like": ["like", C, D],
}


@pytest.fixture
def lists(cfg: MusicConfig, sandbox: Path) -> MusicConfig:
    """Mix has A and B and is the playlist of liked songs; C and D are new to it."""
    cfg = extend(sandbox, '\n[library]\nliked = "Mix"\n')
    write(cfg, "Mix", A, B)
    write(cfg, "New", C, D)
    (sandbox / "rows.json").write_text(json.dumps(ROWS), encoding="utf-8")
    return cfg


def put(cfg: MusicConfig, way: str, *more: str) -> None:
    rows = str(cfg.tracks_dir.parent / "rows.json")
    assert cli(cfg, *more, *(word.format(rows=rows) for word in WAYS[way])) == 0


@pytest.mark.parametrize("way", WAYS)
def test_every_way_to_add_puts_songs_at_the_top_in_their_order(lists: MusicConfig, way: str) -> None:
    put(lists, way)
    assert files(lists, "Mix") == [C, D, A, B]


@pytest.mark.parametrize("way", WAYS)
def test_every_way_to_add_asks_the_setting(lists: MusicConfig, way: str) -> None:
    assert cli(lists, "config", "set", "library.add_to", "bottom") == 0
    put(lists, way)
    assert files(lists, "Mix") == [A, B, C, D]


def test_a_named_position_wins(lists: MusicConfig) -> None:
    assert cli(lists, "add", "-p", "Mix", "--from-playlist", "New", "--at", "2") == 0
    assert files(lists, "Mix") == [A, C, D, B]
    assert cli(lists, "undo", "Mix") == 0
    assert cli(lists, "query", "--", "list New | add Mix --at end") == 0
    assert files(lists, "Mix") == [A, B, C, D]


def test_one_song_after_another_is_the_first_each_time(lists: MusicConfig) -> None:
    for label in LABELS[2:]:
        assert cli(lists, "add", label, "-p", "Mix") == 0
    assert files(lists, "Mix") == [D, C, A, B]


@pytest.mark.parametrize(
    ("at", "expected"), [("2", [A, C, D, B]), ("-2", [A, C, D, B]), ("end", [A, B, C, D])]
)
def test_the_rows_of_a_batch_are_not_turned_round(lists: MusicConfig, at: str, expected: list[str]) -> None:
    rows = str(lists.tracks_dir.parent / "rows.json")
    source = FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Mix", 2)])
    assert cli(lists, "batch", rows, "-p", "Mix", "--at", at) == 0
    assert files(lists, "Mix") == expected
    run(lists, source)
    assert files(lists, "Mix") == expected


def test_a_batch_goes_on_behind_songs_that_it_moves(lists: MusicConfig, sandbox: Path) -> None:
    """B was there: when it leaves its old place, the places behind it change."""
    rows = [{"query": LABELS[i]} for i in (2, 1, 3, 0)]
    (sandbox / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
    put(lists, "batch")
    assert files(lists, "Mix") == [C, D, A, B]
    assert cli(lists, "batch", str(sandbox / "rows.json"), "-p", "Mix", "--move") == 0
    assert files(lists, "Mix") == [C, B, D, A]


@pytest.mark.parametrize("way", ["stage", "batch"])
def test_added_songs_stay_at_the_top_after_a_sync(lists: MusicConfig, way: str) -> None:
    """Pins that were there before keep their place among the others."""
    source = FakeSource([remote("One", "Alpha", "Mix", 1)])
    pin_track(lists.state_dir, "Mix", B, LABELS[1], 1, position="end")
    run(lists, source)
    assert files(lists, "Mix") == [A, B]
    put(lists, way)
    assert files(lists, "Mix") == [C, D, A, B]
    run(lists, source)
    assert files(lists, "Mix") == [C, D, A, B]
    assert cli(lists, "remove", "Mix", "1") == 0
    run(lists, source)
    assert files(lists, "Mix") == [D, A, B], "the others stay at the top"


def test_an_import_keeps_its_own_order(lists: MusicConfig, sandbox: Path) -> None:
    (sandbox / "Other.m3u8").write_text(f"#EXTM3U\nTracks/{C}\nTracks/{D}\n", encoding="utf-8")
    assert cli(lists, "import", str(sandbox / "Other.m3u8"), "-p", "Mix", "--no-download") == 0
    assert files(lists, "Mix") == [A, B, C, D]


def test_another_value_is_refused(cfg: MusicConfig, sandbox: Path) -> None:
    with pytest.raises(SettingError, match=r"library\.add_to must be one of top, bottom"):
        position_for_new(extend(sandbox, '\n[library]\nadd_to = "middle"\n'))

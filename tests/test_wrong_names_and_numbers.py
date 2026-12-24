"""A wrong name or number in a command changes nothing, and one bad row stops no others."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.services.ytmusic import PushState
from tests.fake_ytmusic import YTMusic
from tests.test_playlist_command import A, B, C, call, write
from tests.test_sync_engine import files


def test_a_bad_position_is_one_failed_row_of_a_batch(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    rows = [
        {"query": str(cfg.tracks_dir / file), "playlist": "Mix", "position": position}
        for file, position in ((A, ""), (B, "abc"), (C, "start"))
    ]
    batch = tmp_path / "songs.json"
    batch.write_text(json.dumps(rows))
    data = call(cfg, capsys, "batch", str(batch), code=1)["data"]
    assert [item["row"] for item in data["items"]] == [1, 3]
    assert [row["row"] for row in data["failed"]] == [2] and data["errors"] == 1
    assert files(cfg, "Mix") == [C, A]


def test_a_bad_position_for_all_rows_is_a_wrong_argument(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    batch = tmp_path / "songs.json"
    batch.write_text(json.dumps([{"query": str(cfg.tracks_dir / A), "playlist": "Mix"}]))
    assert "abc" in call(cfg, capsys, "batch", str(batch), "--at", "abc", code=2)["error"]["message"]


def test_nothing_is_pushed_when_one_name_is_wrong(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = YTMusic(tmp_path, monkeypatch)
    write(cfg, "Mix", A)
    assert "Typo" in call(cfg, capsys, "push", "ytmusic", "Mix", "Typo", code=2)["error"]["message"]
    assert not account.exists


def test_two_pushes_at_the_same_time_keep_what_both_found(cfg: MusicConfig) -> None:
    earlier = PushState(cfg.state_dir)
    earlier.playlists = {"Old": "PL0", "Gone": "PL9"}
    earlier.note(C, "v0", "search")
    earlier.save()
    first, second = PushState(cfg.state_dir), PushState(cfg.state_dir)
    first.playlists["Mix"] = "PL1"
    first.note(A, "v1", "search")
    del first.playlists["Gone"]
    second.playlists["Party"] = "PL2"
    second.note(B, "v2", "sync")
    second.note(C, None, "")
    first.save()
    second.save()
    for state in (second, PushState(cfg.state_dir)):
        assert state.playlists == {"Old": "PL0", "Mix": "PL1", "Party": "PL2"}
        assert state.videos == {A: "v1", B: "v2"}
        assert state.known(A, "search") == "v1" and state.known(B, "sync") == "v2"


def test_a_state_can_be_saved_again(cfg: MusicConfig) -> None:
    state = PushState(cfg.state_dir)
    state.playlists["Mix"] = "PL1"
    state.save()
    PushState(cfg.state_dir).save()
    del state.playlists["Mix"]
    state.save()
    assert PushState(cfg.state_dir).playlists == {}


@pytest.mark.parametrize("line", ["#EXTINF:-1,Alpha - One", "#EXTINF:inf,Alpha - One"])
def test_an_unknown_length_counts_as_none(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], line: str
) -> None:
    (cfg.playlists_dir / "Mix.m3u8").write_text(f"#EXTM3U\n{line}\n../Tracks/{A}\n")
    [info] = call(cfg, capsys, "list", "--playlists")["data"]
    assert (info["duration"], info["untimed"]) == (0, 1)


@pytest.mark.parametrize(
    "command", ["slice Mix New --exclude Typo", "remove Typo One", "remove One -p Mix Typo"]
)
def test_a_playlist_that_is_not_there_is_not_an_empty_one(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    write(cfg, "Mix", A, B)
    assert "Typo" in call(cfg, capsys, *command.split(), code=2)["error"]["message"]
    assert open_app(cfg).store.names() == ["Mix"] and files(cfg, "Mix") == [A, B]


@pytest.mark.parametrize(
    ("target", "left"),
    [("1979", ["a.mp3", "b.mp3"]), ("2", ["a.mp3", "Pumpkins - 1979.mp3"]), ("²", ["a.mp3", "b.mp3"])],
)
def test_remove_takes_a_number_that_is_no_position_for_a_text(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], target: str, left: list[str]
) -> None:
    third = "Pumpkins - 1979.mp3" if target != "²" else "x².mp3"
    write(cfg, "Num", "a.mp3", "b.mp3", third)
    call(cfg, capsys, "remove", "Num", target)
    assert files(cfg, "Num") == left


def test_remove_0_removes_nothing(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    """It is the usual mistake of somebody who counts from 0."""
    write(cfg, "Num", "Song 10.mp3", B)
    call(cfg, capsys, "remove", "Num", "0", code=1)
    assert len(files(cfg, "Num")) == 2


@pytest.mark.parametrize("command", [["unlike"], ["like", "--toggle"]])
def test_a_liked_song_whose_file_is_gone_can_be_unliked(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    call(cfg, capsys, "like", A, B)
    (cfg.tracks_dir / A).unlink()
    assert call(cfg, capsys, *command, A)["data"]["unliked"] == [A]
    assert files(cfg, "Liked") == [B]


@pytest.mark.parametrize("options", [[], ["--reverse"]])
@pytest.mark.parametrize("key", ["artist", "title", "duration"])
def test_slice_and_playlist_sort_have_one_order(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], key: str, options: list[str]
) -> None:
    names = ["The Zed - Élan.mp3", "Émile - Zoo.mp3", "Fox - The Apple.mp3", "Fox - Bee.mp3"]
    for name in names:
        (cfg.tracks_dir / name).write_bytes((cfg.tracks_dir / A).read_bytes())
    write(cfg, "Mix", *names)
    call(cfg, capsys, "slice", "Mix", "Part", "--sort", key, *options)
    call(cfg, capsys, "playlist", "sort", "Mix", key, *options)
    assert files(cfg, "Part") == files(cfg, "Mix")
    if key == "artist" and not options:
        assert [name.partition(" - ")[0] for name in files(cfg, "Part")] == ["Émile", "Fox", "Fox", "The Zed"]

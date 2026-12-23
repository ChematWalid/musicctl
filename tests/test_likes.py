"""Liked songs: a playlist with a name that is found, kept and followed; `like`, `unlike` and what tells of them."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from musicctl.commands import likes
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.liked import liked_files, liked_name
from musicctl.core.manifest import load_manifest
from musicctl.core.store import PlaylistStore
from musicctl.services.control import Status
from musicctl.services.recommend import pick_seeds
from musicctl.sync.state import SyncedPlaylists
from tests.test_playlist_command import A, B, C, call, write
from tests.test_sync_engine import FakeSource, files, remote, run

type Do = Callable[..., Any]


@pytest.fixture
def do(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> Do:
    def do(*args: str, code: int = 0) -> Any:
        envelope = call(cfg, capsys, *args, code=code)
        return envelope["data"] if code == 0 else envelope["error"]["message"]

    return do


def fresh(cfg: MusicConfig) -> PlaylistStore:
    """The store with the config as it is on disk now."""
    return PlaylistStore(load_config(cfg.path))


def test_like_unlike_and_toggle(cfg: MusicConfig, do: Do) -> None:
    assert do("liked") == {"playlist": "Liked", "files": []}
    assert do("like", A, B, A) == {"playlist": "Liked", "liked": [A, B], "unliked": []}
    assert do("like", A) == {"playlist": "Liked", "liked": [], "unliked": []}
    assert do("like", "--toggle", B, C) == {"playlist": "Liked", "liked": [C], "unliked": [B]}
    assert do("liked")["files"] == files(cfg, "Liked") == [A, C]
    assert [pin["file"] for pin in load_manifest(cfg.state_dir)["Liked"]] == [A, C], "a sync keeps them"
    assert do("unlike", A)["unliked"] == [A]
    do("undo", "Liked")
    assert files(cfg, "Liked") == [A, C]
    assert "liked" not in (cfg.path or Path()).read_text(), "the usual name needs no setting"


def test_unlike_removes_a_song_that_is_there_twice(cfg: MusicConfig, do: Do) -> None:
    write(cfg, "Liked", A, B, A)
    do("unlike", A)
    assert files(cfg, "Liked") == [B]


def test_a_file_that_is_not_there_changes_nothing(cfg: MusicConfig, do: Do) -> None:
    assert "no file 'x.mp3'" in do("like", A, "x.mp3", code=2)
    assert "no file" in do("like", f"../Tracks/{A}", code=2)
    assert not fresh(cfg).names()


def test_the_song_that_plays(cfg: MusicConfig, do: Do, monkeypatch: pytest.MonkeyPatch) -> None:
    now = Status()
    monkeypatch.setattr(likes, "status", lambda cfg: now)
    assert "Nothing is playing" in do("like", code=1)
    now = Status("mpv", "paused", "Alpha", "One", file=A)
    assert do("like")["liked"] == [A] and do("like", "--toggle")["unliked"] == [A]
    now = Status("mpv", "playing", "New", "Song", url="https://youtu.be/x", preview=True)
    assert "'New - Song' is not in your library" in do("like", code=1)


@pytest.mark.parametrize("name", ["Liked Songs", "favourites"])
def test_a_playlist_that_exists_is_taken_and_kept(cfg: MusicConfig, do: Do, name: str) -> None:
    write(cfg, name, B)
    assert do("like", A)["playlist"] == name
    assert files(cfg, name) == [B, A]
    write(cfg, "Liked", C)
    assert liked_name(fresh(cfg)) == name, "a later one does not take its place"


def test_the_setting_and_a_rename(cfg: MusicConfig, do: Do) -> None:
    do("config", "set", "library.liked", "Best")
    assert do("like", A)["playlist"] == "Best"
    do("playlist", "rename", "Best", "Loved")
    assert liked_name(fresh(cfg)) == "Loved" and do("liked")["files"] == [A]
    do("undo", "Loved")
    assert do("liked") == {"playlist": "Best", "files": [A]}
    do("playlist", "delete", "Best")
    assert do("liked")["files"] == []
    assert do("like", B)["liked"] == [B] and files(cfg, "Best") == [B], "made again"


def test_renaming_the_unset_one_is_followed_and_others_are_not(cfg: MusicConfig, do: Do) -> None:
    do("like", A)
    write(cfg, "Mix", B)
    do("playlist", "rename", "Mix", "Mixed")
    assert liked_name(fresh(cfg)) == "Liked"
    do("playlist", "rename", "Liked", "Hearts")
    assert liked_files(fresh(cfg)) == {A}


def test_everything_tells_what_is_liked(cfg: MusicConfig, do: Do) -> None:
    do("like", A)
    assert [row["file"] for row in do("list", "--where", "liked:yes")] == [A]
    rows = do("list", "--where", " ")
    assert [row["file"] for row in rows if row["liked"]] == [A] and len(rows) > 1
    assert do("show", A)["liked"] is True and do("show", B)["liked"] is False
    assert [t["liked"] for t in do("query", "library | where liked:no")["tracks"]] == [False] * (
        len(rows) - 1
    )


def test_unliking_what_a_service_brings_back_warns(
    cfg: MusicConfig, do: Do, capsys: pytest.CaptureFixture[str]
) -> None:
    write(cfg, "Liked", A)
    do("like", B)
    SyncedPlaylists(cfg.state_dir).set("spotify", ["Liked"])
    assert not call(cfg, capsys, "unlike", B)["meta"]["warnings"], "it was only here"
    [warning] = call(cfg, capsys, "unlike", A)["meta"]["warnings"]
    assert "unlike it there too" in warning


def test_a_like_survives_a_sync(cfg: MusicConfig, do: Do) -> None:
    source = FakeSource([remote("One", "Alpha", "Liked", 1)])
    run(cfg, source)
    do("like", B)
    run(cfg, source)
    assert files(cfg, "Liked") == [A, B]


def test_liked_songs_are_seeds_when_nothing_was_played(cfg: MusicConfig, do: Do) -> None:
    write(cfg, "Other", B, C)
    do("like", A)
    assert pick_seeds(fresh(cfg), [], [], from_history=False) == [Path(A).stem]

"""What is changed while a sync downloads stays, and nothing that the sync did not know is deleted."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import ID3, TIT2, TPE1

from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.core.jobs import Job, JobCancelled
from musicctl.server import Service
from musicctl.sources import SOURCES
from musicctl.sources.base import RemoteTrack
from musicctl.sources.spotify import download as spotify_download
from tests.test_sync_engine import FakeSource, remote


class Busy(FakeSource):
    """Things happen while it downloads."""

    def __init__(self, tracks: list[RemoteTrack], happens: Callable[[], None]) -> None:
        super().__init__(tracks)
        self.happens = happens

    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: Any = None
    ) -> list[Path]:
        self.happens()
        return super().download(cfg, tracks, workdir, progress)


@pytest.fixture
def sync(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., dict[str, Any]]:
    """`sync(tracks, during, *options)`: each of `during` is a command that has to work while songs are downloaded."""
    service = Service(sandbox / "config.toml")

    def run(tracks: list[RemoteTrack], during: list[list[str]], *options: str) -> dict[str, Any]:
        def happens() -> None:
            for args in during:
                answer = service.command(["--lock-timeout", "0", *args])
                assert answer["ok"], (args, answer["error"])

        monkeypatch.setitem(SOURCES._items, "fake", Busy(tracks, happens))
        return service.command(["sync", "fake", *options])

    return run


def files(cfg: MusicConfig, playlist: str) -> list[str]:
    return [entry.filename for entry in open_app(cfg).store.load(playlist)]


MIX = [remote("One", "Alpha", "Mix", 1), remote("New", "Zeta", "Mix", 2)]


def test_edits_during_the_downloads_stay(cfg: MusicConfig, sync: Callable[..., dict[str, Any]]) -> None:
    during = [
        ["like", "Alpha - One.mp3"],
        ["add", "Beta - Two", "-p", "Mix"],
        ["playlist", "create", "Gym"],
        ["add", "Gamma - Three", "-p", "Gym"],
    ]
    answer = sync(MIX, during)
    assert answer["ok"], answer["error"]
    assert files(cfg, "Mix") == ["Alpha - One.mp3", "Zeta - New.mp3", "Beta - Two.mp3"]
    assert files(cfg, "Liked") == ["Alpha - One.mp3"] and files(cfg, "Gym") == ["Gamma - Three.mp3"]


def test_only_songs_that_were_there_before_are_pruned(
    cfg: MusicConfig, tmp_path: Path, sync: Callable[..., dict[str, Any]]
) -> None:
    mine = tmp_path / "Mine - Song.mp3"
    mine.write_bytes(b"mine")
    assert sync(MIX, [["import", str(mine)]], "--prune-orphans")["ok"]
    assert {p.name for p in cfg.tracks_dir.iterdir()} == {"Alpha - One.mp3", "Zeta - New.mp3", mine.name}


def test_a_library_whose_disk_goes_during_the_downloads_keeps_its_playlists(
    cfg: MusicConfig, sandbox: Path, sync: Callable[..., dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert sync(MIX, [])["ok"]
    index = open_app(cfg).store.index_path("Mix")
    before = index.read_bytes()

    class Unplugged(FakeSource):
        def download(self, cfg: MusicConfig, tracks: list[RemoteTrack], *_: Any) -> list[Path]:
            cfg.tracks_dir.rename(sandbox / "elsewhere")
            return []

    monkeypatch.setitem(SOURCES._items, "fake", Unplugged([*MIX, remote("More", "Zeta", "Mix", 3)]))
    answer = Service(sandbox / "config.toml").command(["sync", "fake"])
    assert not answer["ok"] and "not there" in answer["error"]["message"]
    assert index.read_bytes() == before


def test_a_cancelled_batch_keeps_the_songs_that_are_finished(
    cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stopped(_bin: str, _cfg: MusicConfig, _tracks: list[RemoteTrack], _m3u: Path, folder: Path) -> int:
        tags = ID3()
        tags.add(TPE1(encoding=3, text=["Zeta"]))
        tags.add(TIT2(encoding=3, text=["New"]))
        (folder / "Zeta - New.mp3").write_bytes(b"")
        tags.save(folder / "Zeta - New.mp3")
        (folder / "Zeta - Half.mp3").write_bytes(b"half")
        raise JobCancelled("Cancelled.")

    monkeypatch.setattr(spotify_download, "_download", stopped)
    before = {p.name for p in cfg.tracks_dir.iterdir()}
    wanted = [remote("New", "Zeta", "Mix", 1), remote("Half", "Zeta", "Mix", 2)]
    with Job().active(), pytest.raises(JobCancelled):
        spotify_download.download_tracks("spotdl", cfg, wanted, tmp_path)
    assert {p.name for p in cfg.tracks_dir.iterdir()} == before | {"Zeta - New.mp3"}


def test_two_syncs_never_run_at_once(
    cfg: MusicConfig, sandbox: Path, sync: Callable[..., dict[str, Any]]
) -> None:
    answers: list[dict[str, Any]] = []
    service = Service(sandbox / "config.toml")

    class Second(list[list[str]]):
        def __iter__(self) -> Any:
            thread = threading.Thread(
                target=lambda: answers.append(service.command(["--lock-timeout", "0", "sync", "fake"]))
            )
            thread.start()
            thread.join(30)
            return iter(())

    assert sync(MIX, Second())["ok"]
    assert answers[0]["error"]["exit_code"] == 3
    assert "being downloaded" in answers[0]["error"]["message"]

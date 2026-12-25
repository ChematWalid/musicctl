"""What is changed while a sync downloads stays, and nothing that the sync did not know is deleted."""

from __future__ import annotations

import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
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
from tests.conftest import wait_for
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


def test_a_song_of_another_process_is_not_pruned(
    cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """That one has ended, so nothing but the look at the beginning tells that the song is new."""
    mine = tmp_path / "Mine - Song.mp3"
    mine.write_bytes(b"mine")
    words = [sys.executable, "-m", "musicctl", "-c", str(cfg.path), "import", str(mine)]

    def happens() -> None:
        subprocess.run(words, cwd=Path(__file__).parent.parent, check=True, capture_output=True)

    monkeypatch.setitem(SOURCES._items, "fake", Busy(MIX, happens))
    assert Service(cfg.path).command(["sync", "fake", "--prune-orphans"])["ok"]
    assert mine.name in {path.name for path in cfg.tracks_dir.iterdir()}


IMPORT = """
import sys, time
from pathlib import Path
from musicctl.cli import main
from musicctl.download import resolver

copy = resolver.link_or_copy

def slow(src, dst):
    copy(src, dst)
    Path(sys.argv[1]).touch()
    while Path(sys.argv[1]).exists():
        time.sleep(0.02)

resolver.link_or_copy = slow
sys.exit(main(sys.argv[2:]))
"""


@contextmanager
def importing(sandbox: Path, *args: str) -> Iterator[subprocess.Popen[bytes]]:
    """`musicctl import` in a process of its own, which has copied a song and does not go on before the end."""
    copied = sandbox / "copied"
    cmd = [sys.executable, "-c", IMPORT, str(copied), "-c", str(sandbox / "config.toml"), "--json", "import"]
    with subprocess.Popen([*cmd, *args], stdout=subprocess.DEVNULL) as proc:
        try:
            wait_for(copied.exists, lambda: proc.poll() is None)
            yield proc
        finally:
            copied.unlink()


@pytest.fixture
def mine(cfg: MusicConfig, tmp_path: Path) -> list[Path]:
    """Two songs to import; the library has the first one already, as after an import that was killed."""
    folder = tmp_path / "mine"
    folder.mkdir()
    songs = [folder / "Gamma - Three.mp3", folder / "Mine - Söng.mp3"]
    songs[0].write_bytes((cfg.tracks_dir / songs[0].name).read_bytes())
    songs[1].write_bytes(b"mine")
    return songs


def in_library(cfg: MusicConfig) -> set[str]:
    return {path.name for path in cfg.tracks_dir.iterdir()}


SYNCED = {"Alpha - One.mp3", "Zeta - New.mp3"}


def test_a_sync_leaves_what_a_running_import_has_brought(
    cfg: MusicConfig, sandbox: Path, mine: list[Path], sync: Callable[..., dict[str, Any]]
) -> None:
    """Songs that no playlist uses, and that no import brings, are deleted all the same."""
    names = [path.name for path in mine]
    with importing(sandbox, *map(str, mine), "-p", "Own") as proc:
        assert sync(MIX, [], "--prune-orphans")["ok"]
        assert in_library(cfg) == {*SYNCED, *names}
    assert proc.returncode == 0
    assert files(cfg, "Own") == names


def test_what_a_killed_import_left_is_deleted(
    cfg: MusicConfig, sandbox: Path, mine: list[Path], sync: Callable[..., dict[str, Any]]
) -> None:
    with importing(sandbox, *map(str, mine), "-p", "Own") as proc:
        proc.kill()
        proc.wait()
        assert mine[1].name in in_library(cfg)
        assert sync(MIX, [], "--prune-orphans")["ok"]
    assert in_library(cfg) == SYNCED and all(path.exists() for path in mine)


def test_what_an_import_brought_without_a_playlist_is_deleted_by_a_later_sync(
    cfg: MusicConfig, sandbox: Path, mine: list[Path], sync: Callable[..., dict[str, Any]]
) -> None:
    with importing(sandbox, *map(str, mine)):
        pass
    assert mine[1].name in in_library(cfg)
    assert sync(MIX, [], "--prune-orphans")["ok"]
    assert in_library(cfg) == SYNCED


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

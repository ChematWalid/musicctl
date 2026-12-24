"""What can be done while songs are downloaded, and what a download that was cut off leaves behind."""

from __future__ import annotations

import json
import shutil
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.server import Service
from musicctl.smart.warm import stamp
from tests.conftest import wait_for
from tests.fake_downloaders import Downloaders, spotify, video

HOLD = """
import time
held = here / ("hold-" + name)
if held.exists() and "--dump-json" not in args:
    (here / "waits").touch()
    while held.exists():
        time.sleep(0.02)
"""
TIDE = video("right", "Juno Reed - Tide")
LEFT = ".musicctl-download-left"


class Slow(Downloaders):
    """Stand-ins that download only when they are let go."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__(folder, monkeypatch)
        self.folder = folder
        for name in ("yt-dlp", "spotdl"):
            script = folder / name
            text = script.read_text(encoding="utf-8")
            begin = "def song("
            assert text.count(begin) == 1
            script.write_text(text.replace(begin, HOLD + begin), encoding="utf-8", newline="\n")

    @contextmanager
    def held(self, name: str = "yt-dlp") -> Iterator[None]:
        """Until the end of the block, `name` has begun to download and does not finish."""
        (self.folder / f"hold-{name}").touch()
        try:
            yield
        finally:
            (self.folder / f"hold-{name}").unlink()

    def wait(self) -> None:
        wait_for((self.folder / "waits").exists)


@pytest.fixture
def slow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Slow:
    found = Slow(tmp_path / "programs", monkeypatch)
    found.set(youtube=[TIDE], broken=("spotdl",))
    return found


@pytest.fixture
def ask(sandbox: Path) -> Callable[..., dict[str, Any]]:
    service = Service(sandbox / "config.toml")
    return lambda *args: service.command(["--lock-timeout", "0", *args])


@contextmanager
def running(work: Callable[[], dict[str, Any]]) -> Iterator[list[dict[str, Any]]]:
    """`work` in a thread; its answer is in the list after the block."""
    answers: list[dict[str, Any]] = []
    thread = threading.Thread(target=lambda: answers.append(work()))
    thread.start()
    try:
        yield answers
    finally:
        thread.join(60)
    assert not thread.is_alive()


def files(cfg: MusicConfig, playlist: str) -> list[str]:
    return [entry.filename for entry in open_app(cfg).store.load(playlist)]


def tagged(path: Path, title: str) -> Path:
    path.write_bytes(b"")
    ID3().save(path)
    audio = EasyID3(path)
    audio.update({"artist": "Juno Reed", "title": title})
    audio.save()
    return path


def ways_to_add(folder: Path) -> dict[str, list[str]]:
    rows = folder / "songs.json"
    rows.write_text(json.dumps([{"query": "Juno Reed - Tide"}]), encoding="utf-8")
    playlist = folder / "Songs.csv"
    playlist.write_text("artist,title\nJuno Reed,Tide\n", encoding="utf-8")
    return {
        "add": ["add", "Juno Reed - Tide", "-p", "Mix"],
        "batch": ["batch", str(rows), "-p", "Mix"],
        "import": ["import", str(playlist), "-p", "Mix"],
    }


@pytest.mark.parametrize("way", ["add", "batch", "import"])
def test_the_library_can_be_changed_while_a_song_is_downloaded(
    cfg: MusicConfig, tmp_path: Path, slow: Slow, ask: Callable[..., dict[str, Any]], way: str
) -> None:
    tagged(cfg.tracks_dir / "Alpha - One.mp3", "One")
    with running(lambda: ask(*ways_to_add(tmp_path)[way])) as answers, slow.held():
        slow.wait()
        for change in (
            ["like", "Alpha - One"],
            ["playlist", "create", "Gym"],
            ["add", "Beta - Two", "-p", "Mix"],
            ["tag", "edit", "Alpha - One.mp3", "--genre", "Rock"],
        ):
            answer = ask(*change)
            assert answer["ok"], (change, answer["error"])
    assert answers[0]["ok"], answers[0]["error"]
    assert files(cfg, "Liked") == ["Alpha - One.mp3"]
    assert files(cfg, "Mix") == ["Beta - Two.mp3", "Juno Reed - Tide.mp3"]


def test_a_second_download_says_that_the_first_one_runs(
    cfg: MusicConfig, tmp_path: Path, slow: Slow, ask: Callable[..., dict[str, Any]]
) -> None:
    first = ways_to_add(tmp_path)["batch"]
    with running(lambda: ask(*first)) as answers, slow.held():
        slow.wait()
        answer = ask("add", "Juno Reed - Harbour", "-p", "Mix")
        assert answer["error"]["exit_code"] == 3
        assert "download" in answer["error"]["message"].lower()
        assert "sync run" not in answer["error"]["message"]
    assert answers[0]["ok"]


def test_a_song_of_the_user_can_come_in_meanwhile_and_stays(
    cfg: MusicConfig, tmp_path: Path, slow: Slow, ask: Callable[..., dict[str, Any]]
) -> None:
    """spotDL then finds another song for the same name, which is not kept."""
    slow.set(spotdl=[spotify("Tide", seconds=3600)])
    (tmp_path / "mine").mkdir()
    mine = tagged(tmp_path / "mine/Juno Reed - Tide.mp3", "Tide")
    with running(lambda: ask("add", "Juno Reed - Tide", "-p", "Mix")), slow.held("spotdl"):
        slow.wait()
        answer = ask("add", str(mine), "-p", "Own")
        assert answer["ok"], answer["error"]
    assert (cfg.tracks_dir / mine.name).read_bytes() == mine.read_bytes()
    assert files(cfg, "Own") == [mine.name]


@pytest.fixture
def left(cfg: MusicConfig) -> Path:
    """What a power cut leaves of a download."""
    folder = cfg.tracks_dir / LEFT
    folder.mkdir()
    tagged(folder / "Half - Song.mp3", "Song")
    return folder


def test_the_next_download_removes_what_one_left_that_was_cut_off(
    cfg: MusicConfig, slow: Slow, left: Path, ask: Callable[..., dict[str, Any]]
) -> None:
    others = [cfg.tracks_dir / ".musicctl-restore.tmp", cfg.tracks_dir / ".mine"]
    for path in others:
        path.write_bytes(b"")
    assert ask("add", "Juno Reed - Tide", "-p", "Mix")["ok"]
    assert not left.exists()
    assert all(path.exists() for path in others)


def test_nobody_sees_what_is_not_finished(
    cfg: MusicConfig, tmp_path: Path, left: Path, ask: Callable[..., dict[str, Any]]
) -> None:
    def seen() -> str:
        answers = [ask("doctor"), ask("query", "library"), ask("stats", "coverage")]
        assert all(answer["data"] is not None for answer in answers), answers
        return json.dumps([answer["data"] for answer in answers])

    assert not any(LEFT in path or "Half" in path for path, *_ in stamp(cfg.tracks_dir))
    assert "Half" not in seen() and LEFT not in seen()
    other = tmp_path / "other"
    shutil.copytree(cfg.tracks_dir, other)
    looked = ask("--dry-run", "library", "add", "--copy", str(other))
    assert looked["ok"] and "Half" not in json.dumps(looked), looked
    assert looked["data"]["found"] == 4

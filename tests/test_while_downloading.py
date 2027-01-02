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

from tarab.app import open_app
from tarab.core.config import MusicConfig
from tarab.core.downloading import bring_in
from tarab.core.models import TrackResult
from tarab.core.snapshots import Snapshots
from tarab.core.store import PlaylistStore
from tarab.formats.m3u import M3U
from tarab.ops.edit import add_track
from tarab.ops.tracks import still_there
from tarab.phone import Library
from tarab.server import RpcServer, Service
from tarab.smart.warm import stamp
from tests.conftest import wait_for
from tests.fake_downloaders import Downloaders, spotify, video
from tests.test_serve import call
from tests.test_serve_jobs import Listener
from tests.test_serve_jobs import rpc as rpc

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
            ["like", "Alpha - One.mp3"],
            ["playlist", "create", "Gym"],
            ["add", "Beta - Two", "-p", "Mix"],
            ["tag", "edit", "Alpha - One.mp3", "--genre", "Rock"],
        ):
            answer = ask(*change)
            assert answer["ok"], (change, answer["error"])
    assert answers[0]["ok"], answers[0]["error"]
    assert files(cfg, "Liked") == ["Alpha - One.mp3"]
    added_later = ["Juno Reed - Tide.mp3", "Beta - Two.mp3"]
    assert files(cfg, "Mix") == (added_later[::-1] if way == "import" else added_later)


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
    phone = Library(open_app(cfg)).now()
    assert not any("Half" in song.filename for song in phone.songs.values()) and len(phone.songs) == 4
    other = tmp_path / "other"
    shutil.copytree(cfg.tracks_dir, other)
    looked = ask("--dry-run", "library", "add", "--copy", str(other))
    assert looked["ok"] and "Half" not in json.dumps(looked), looked
    assert looked["data"]["found"] == 4


def test_songs_for_a_playlist_that_is_renamed_meanwhile_are_not_lost(
    cfg: MusicConfig, tmp_path: Path, slow: Slow, ask: Callable[..., dict[str, Any]]
) -> None:
    assert ask("add", "Alpha - One", "-p", "Mix")["ok"]
    with running(lambda: ask(*ways_to_add(tmp_path)["batch"])) as answers, slow.held():
        slow.wait()
        assert ask("playlist", "rename", "Mix", "Gym")["ok"]
    assert answers[0]["ok"], answers[0]["error"]
    assert files(cfg, "Gym") == ["Alpha - One.mp3"] and files(cfg, "Mix") == ["Juno Reed - Tide.mp3"]
    [warning] = answers[0]["meta"]["warnings"]
    assert "'Mix' was renamed or deleted meanwhile" in warning


def test_cancel_ends_the_wait_for_other_downloads(tmp_path: Path, slow: Slow, rpc: RpcServer) -> None:
    client = Listener(rpc)
    with slow.held():
        call(rpc, "start", args=ways_to_add(tmp_path)["batch"])
        slow.wait()
        second = call(rpc, "start", args=["add", "Juno Reed - Harbour", "-p", "Mix"])["job"]
        client.until(lambda e: e["type"] == "log" and e["message"] == "Waiting for the downloads...")
        call(rpc, "cancel", job=second)
        ended = client.finished(second)[-1]["envelope"]
        assert ended["error"]["type"] == "JobCancelled"


def test_a_second_job_waits_and_says_so(cfg: MusicConfig, tmp_path: Path, slow: Slow, rpc: RpcServer) -> None:
    client = Listener(rpc)
    slow.set(youtube=[TIDE, video("harbour", "Juno Reed - Harbour")], broken=("spotdl",))
    with slow.held():
        first = call(rpc, "start", args=ways_to_add(tmp_path)["batch"])["job"]
        slow.wait()
        second = call(rpc, "start", args=["--lock-timeout", "0", "add", "Juno Reed - Harbour", "-p", "Mix"])[
            "job"
        ]
        client.until(lambda e: e["type"] == "log" and e["message"] == "Waiting for the downloads...")
    wait_for(lambda: len(files(cfg, "Mix")) == 2)
    assert first != second


def test_one_undo_takes_back_a_whole_list(
    cfg: MusicConfig, tmp_path: Path, ask: Callable[..., dict[str, Any]]
) -> None:
    for number in range(25):
        (cfg.tracks_dir / f"Juno Reed - Song {number}.mp3").write_bytes(b"")
    rows = tmp_path / "songs.json"
    rows.write_text(json.dumps([{"query": f"Juno Reed - Song {n}"} for n in range(25)]), encoding="utf-8")
    assert ask("add", "Alpha - One", "-p", "Mix")["ok"]
    assert ask("batch", str(rows), "-p", "Mix")["ok"]
    assert len(files(cfg, "Mix")) == 26
    assert ask("undo", "Mix")["ok"]
    assert files(cfg, "Mix") == ["Alpha - One.mp3"]


def test_an_edit_in_the_middle_of_a_list_can_be_taken_back_by_itself(cfg: MusicConfig) -> None:
    def add(store: PlaylistStore, stem: str) -> None:
        add_track(store, "Mix", TrackResult(cfg.tracks_dir / f"{stem}.mp3", stem, 1), position="end")

    user = open_app(cfg).store
    run = user.for_one_undo()
    add(run, "Alpha - One")
    add(run, "Beta - Two")
    add(user, "Gamma - Three")
    add(run, "Delta - Four")
    kept = [len(M3U.read(path)) for path in Snapshots(cfg.state_dir).list("Mix")]
    assert kept == [0, 2, 3]


def test_a_song_that_was_merged_meanwhile_leads_to_the_one_that_stayed(
    cfg: MusicConfig, caplog: pytest.LogCaptureFixture
) -> None:
    store = open_app(cfg).store
    stems = ("Alpha - One", "Beta - Two", "Gamma - Three")
    entries = [store.entry_for(TrackResult(cfg.tracks_dir / f"{stem}.mp3", stem, 1)) for stem in stems]
    (cfg.tracks_dir / "Alpha - One.mp3").unlink()
    (cfg.tracks_dir / "Beta - Two.mp3").unlink()
    cfg.state_dir.mkdir(exist_ok=True)
    merged = json.dumps({"Alpha - One.mp3": "Delta - Four.mp3"})
    (cfg.state_dir / "merged_files.json").write_text(merged, encoding="utf-8")
    assert [e.filename for e in still_there(store, entries)] == ["Delta - Four.mp3", "Gamma - Three.mp3"]
    assert "Beta - Two" in caplog.text


def test_a_song_never_takes_the_place_of_another(cfg: MusicConfig, tmp_path: Path) -> None:
    new = tmp_path / "Alpha - One.mp3"
    new.write_bytes(b"new")
    new.with_suffix(".lrc").write_text("new", encoding="utf-8")
    before = (cfg.tracks_dir / new.name).read_bytes()
    assert bring_in(new, cfg.tracks_dir) == cfg.tracks_dir / new.name
    assert (cfg.tracks_dir / new.name).read_bytes() == before
    assert not (cfg.tracks_dir / "Alpha - One.lrc").exists()


def test_what_changes_the_place_of_the_library_waits_for_the_downloads(
    tmp_path: Path, slow: Slow, ask: Callable[..., dict[str, Any]]
) -> None:
    backup = str(tmp_path / "backup.zip")
    assert ask("backup", "-o", backup)["ok"]
    with running(lambda: ask(*ways_to_add(tmp_path)["batch"])), slow.held():
        slow.wait()
        for args in (["restore", backup], ["library", "use", str(tmp_path / "other")]):
            answer = ask("--lock-timeout", "0", *args)
            assert answer["error"]["exit_code"] == 3, args
            assert "being downloaded" in answer["error"]["message"]

"""
Moving the library: at every moment one place is complete, and only what was compared is deleted.

The hook cannot be removed again, so `on` turns it off.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core import copying
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.fsutil import atomic_write_text
from musicctl.core.jobs import JobCancelled
from musicctl.core.lock import library_lock
from musicctl.core.store import PlaylistStore
from musicctl.errors import FileInUseError
from musicctl.ops.library import afterwards, checking, clearing, meter, moving
from musicctl.services import last_played
from musicctl.services.control import following
from musicctl.services.place import Place, Song
from tests.conftest import on_linux

SHM = Path("/dev/shm")
SONGS = {
    "Juno Reed - Harbour.mp3": b"harbour" * 400,
    "Mira Vale - #1.mp3": b"one" * 300,
    "\u0645\u064a\u0631\u0627 - \u0628\u062d\u0631.mp3": b"arabic" * 200,
    "\u30df\u30e9 - \u6d77.flac": b"japanese" * 200,
    "#Mira - Low.opus": b"low" * 100,
}
LISTS = {"Mix": list(SONGS)[:3], "\u6d77": list(SONGS)[2:]}
ADDED = 1_600_000_000_123_456_700
"""NTFS keeps steps of 100 ns."""


class Killed(BaseException):
    """The process ends here: not even `finally` can change a file after it."""


@dataclass
class Disk:
    """Watches every change of files while it is `on`, and can end the process before one of them."""

    on: bool = False
    kill_at: int = 0
    changes: int = 0
    kill_when: Callable[[], bool] | None = None
    before_delete: Callable[[Path], None] | None = None
    deleted: list[Path] = field(default_factory=list)

    def __call__(self, event: str, args: tuple[Any, ...]) -> None:
        if not self.on or not self._changes(event, args):
            return
        self.changes += 1
        if self.kill_when and self.kill_when():
            self.kill_at = self.changes
        if self.kill_at and self.changes >= self.kill_at:
            raise Killed
        if event == "os.remove" and self.before_delete:
            self.on = False
            try:
                self.before_delete(Path(os.fsdecode(args[0])))
            finally:
                self.on = True

    @staticmethod
    def _changes(event: str, args: tuple[Any, ...]) -> bool:
        """`os.fdopen` changes nothing, and nobody would close the file."""
        if event == "open":
            if isinstance(args[0], int):
                return False
            return bool((args[2] or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
        return event in (
            "os.link",
            "os.symlink",
            "os.rename",
            "os.remove",
            "os.mkdir",
            "os.rmdir",
            "os.utime",
        )


DISK = Disk()
sys.addaudithook(lambda event, args: DISK(event, args))


@pytest.fixture(autouse=True)
def disk(monkeypatch: pytest.MonkeyPatch) -> Iterator[Disk]:
    """`sync` would wait for the whole computer."""
    monkeypatch.setattr(os, "sync", lambda: None, raising=False)
    DISK.__init__()  # type: ignore[misc]
    yield DISK
    DISK.on = False


@pytest.fixture(params=["same drive", "other drive"])
def target(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Path]:
    """A folder for the library that is not there yet."""
    if request.param == "same drive":
        yield tmp_path / "new" / "Music"
        return
    if not SHM.is_dir() or SHM.stat().st_dev == tmp_path.stat().st_dev:
        pytest.skip("needs a second drive")
    folder = Path(tempfile.mkdtemp(dir=SHM, prefix="musicctl-test-"))
    yield folder / "Music"
    shutil.rmtree(folder)


def make(root: Path) -> Path:
    """A library with songs, lyrics, playlists with links; returns its config file."""
    old, config = root / "old", root / "config.toml"
    (old / "Tracks").mkdir(parents=True)
    for number, (name, content) in enumerate(SONGS.items()):
        (old / "Tracks" / name).write_bytes(content)
        os.utime(old / "Tracks" / name, ns=(ADDED, ADDED + number * 100))
    (old / "Tracks" / "Juno Reed - Harbour.lrc").write_text("[00:01.00]water")
    paths = {"tracks_dir": old / "Tracks", "playlists_dir": old / "Playlists", "state_dir": root / "state"}
    lines = [f"{key} = {json.dumps(str(path))}" for key, path in paths.items()]
    config.write_text("# mine\n[paths]\n" + "\n".join(lines) + '\n\n[sync]\nlink_mode = "hardlink"\n')
    store = PlaylistStore(load_config(config))
    for name, songs in LISTS.items():
        text = "#EXTM3U\n" + "".join(f"#EXTINF:5,{Path(s).stem}\n../Tracks/{s}\n" for s in songs)
        store.save(name, store.codec.loads(text))
    return config


def move(config: Path, target: Path, *options: str) -> int:
    return main(["-c", str(config), "-q", "library", "move", str(target), *options])


def break_off(config: Path, target: Path, disk: Disk) -> None:
    """Kill a move when three songs are ready."""
    journal = config.parent / "state" / "library_move.jsonl"
    disk.kill_when = lambda: journal.is_file() and journal.stat().st_size > 0 and _lines(journal) >= 3
    disk.on = True
    with pytest.raises(Killed):
        move(config, target)
    disk.on = False


def _lines(journal: Path) -> int:
    return journal.read_text(encoding="utf-8").count("\n")


def in_use(config: Path) -> Path:
    return load_config(config).tracks_dir.parent


def assert_complete(config: Path) -> None:
    """The library that the config names has every song, and playlists that lead to them."""
    cfg = load_config(config)
    for name, content in SONGS.items():
        assert (cfg.tracks_dir / name).read_bytes() == content
    store = PlaylistStore(cfg)
    assert sorted(store.names()) == sorted(LISTS)
    for name, songs in LISTS.items():
        assert [e.filename for e in store.load(name)] == songs
        for entry in store.load(name):
            assert (cfg.playlists_dir / entry.path_str).is_file()
            assert (store.folder(name) / entry.filename).samefile(cfg.tracks_dir / entry.filename)


def assert_moved(config: Path, target: Path) -> None:
    """Alone, the other file proves nothing."""
    assert in_use(config) == target
    assert_complete(config)
    assert not (config.parent / "old" / "Tracks").exists()
    assert not (config.parent / "old" / "Playlists").exists()
    assert not (config.parent / "state" / "library_move.json").exists()
    assert not list(target.rglob(".musicctl-*"))
    for number, name in enumerate(SONGS):
        assert (target / "Tracks" / name).stat().st_mtime_ns == ADDED + number * 100
        assert (target / "Tracks" / name).stat().st_nlink == 1 + sum(
            name in songs for songs in LISTS.values()
        )


def test_move(tmp_path: Path, target: Path) -> None:
    config = make(tmp_path)
    assert move(config, target) == 0
    assert_moved(config, target)
    assert not list((tmp_path / "state").glob("library_move*"))
    assert (target / "Tracks" / "Juno Reed - Harbour.lrc").read_text() == "[00:01.00]water"
    assert config.read_text().startswith("# mine\n")


def test_killed_at_every_change(tmp_path: Path, target: Path, disk: Disk) -> None:
    """
    Wherever it ends, the library in use is complete, and the same command goes on to the end.

    The code 2 says that it is there already. It did meet the copies, the config and the deletions.
    """
    kill_at, done = 0, False
    while not done:
        kill_at += 1
        root, place = tmp_path / f"run{kill_at}", target.parent / f"run{kill_at}" / "Music"
        root.mkdir()
        config = make(root)
        disk.changes, disk.kill_at, disk.on = 0, kill_at, True
        try:
            assert move(config, place) == 0
            done = True
        except Killed:
            pass
        finally:
            disk.on = False
        assert_complete(config)
        assert move(config, place) == (2 if done else 0) or in_use(config) == place
        assert_moved(config, place)
        shutil.rmtree(root)
        shutil.rmtree(place.parent)
    assert kill_at > 40


def test_nothing_is_deleted_before_its_copy_is_right(tmp_path: Path, target: Path, disk: Disk) -> None:
    config, old = make(tmp_path), tmp_path / "old"
    content = {path: path.read_bytes() for path in old.rglob("*") if path.is_file()}

    def check(path: Path) -> None:
        if path in content:
            assert in_use(config) == target
            assert (target / path.relative_to(old)).read_bytes() == content[path]
            disk.deleted.append(path)

    disk.before_delete, disk.on = check, True
    assert move(config, target) == 0
    disk.on = False
    assert sorted(disk.deleted) == sorted(content)


def test_a_copy_that_is_different_deletes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: Path
) -> None:
    if target.is_relative_to(tmp_path):
        pytest.skip("nothing is copied on one drive")
    config, write = make(tmp_path), copying._write

    def damaged(source: Path, part: Path, tick: copying.Tick) -> bytes:
        found = write(source, part, tick)
        if source.name.startswith("Mira Vale"):
            part.write_bytes(b"X" + part.read_bytes()[1:])
        return found

    monkeypatch.setattr(copying, "_write", damaged)
    assert move(config, target) == 1
    assert in_use(config) == tmp_path / "old"
    assert_complete(config)
    assert not (target / "Tracks" / "Mira Vale - #1.mp3").exists()
    monkeypatch.undo()
    monkeypatch.setattr(os, "sync", lambda: None, raising=False)
    assert move(config, target) == 0
    assert_moved(config, target)


@pytest.mark.parametrize("when", ["before the config", "after the config"])
def test_a_file_that_changes_meanwhile(
    tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    """Changed before the config: copied again. After it: the old file stays and is named."""
    config, name = make(tmp_path), "Juno Reed - Harbour.mp3"
    song, module, function = tmp_path / "old" / "Tracks" / name, moving, "settle_all"
    if when == "after the config":
        function = "tell_players"
    real, calls = getattr(module, function), []

    def replaced(*args: Any) -> Any:
        if not calls:
            calls.append(1)
            atomic_write_text(song, "new tags")
        return real(*args)

    if when == "before the config":
        brought = moving._Mover._bring

        def bring(self: Any, old: Path) -> bool:
            found = brought(self, old)
            if self.journal.get(song) and not calls:
                calls.append(1)
                atomic_write_text(song, "new tags")
            return found

        monkeypatch.setattr(moving._Mover, "_bring", bring)
    else:
        monkeypatch.setattr(module, function, replaced)
    assert move(config, target) == 0
    assert in_use(config) == target
    if when == "before the config":
        assert (target / "Tracks" / name).read_text() == "new tags"
        assert not song.exists()
    else:
        assert song.read_text() == "new tags"
        assert (target / "Tracks" / name).read_bytes() == SONGS[name]


def test_other_files_stay_and_are_named(
    tmp_path: Path, target: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What is in the folder of a playlist is only seen at the end."""
    config, old = make(tmp_path), tmp_path / "old"
    others = [
        old / "Tracks" / "cover.jpg",
        old / "Tracks" / "Album" / "x.mp3",
        old / "Playlists" / "Mix" / "a.txt",
    ]
    for path in others:
        path.parent.mkdir(exist_ok=True)
        path.write_text("mine")
    assert main(["-c", str(config), "-n", "--json", "library", "move", str(target)]) == 0
    would_stay = json.loads(capsys.readouterr().out)["data"]["left"]
    assert in_use(config) == old and not target.exists()
    assert main(["-c", str(config), "--json", "library", "move", str(target)]) == 0
    left = json.loads(capsys.readouterr().out)["data"]["left"]
    assert left == sorted(map(str, (others[0], others[1].parent, others[2].parent)))
    assert set(would_stay) == set(left[1:])
    assert all(path.read_text() == "mine" for path in others)
    assert [path.name for path in (old / "Playlists" / "Mix").iterdir()] == ["a.txt"]


def test_too_little_space(tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if target.is_relative_to(tmp_path):
        pytest.skip("one drive needs no space")
    config = make(tmp_path)
    monkeypatch.setattr(checking, "free_space", lambda path: 1000)
    assert move(config, target) == 1
    assert not target.exists() and not list((tmp_path / "state").glob("library_move*"))
    assert_complete(config)


def test_drive_full_in_the_middle(tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The lyrics count, and the two that were ready do not."""
    config, brought, calls = make(tmp_path), moving._Mover._song, []

    def full(self: Any, *args: Any) -> Any:
        calls.append(1)
        if len(calls) == 3:
            raise OSError(28, "No space left on device")
        return brought(self, *args)

    monkeypatch.setattr(moving._Mover, "_song", full)
    assert move(config, target) == 1
    assert in_use(config) == tmp_path / "old"
    assert_complete(config)
    assert move(config, target) == 0
    assert len(calls) == 3 + len(SONGS) + 1 - 2
    assert_moved(config, target)


@on_linux("folders have no such rights there")
def test_no_rights(tmp_path: Path) -> None:
    """The old files could not be deleted."""
    config, closed = make(tmp_path), tmp_path / "closed"
    closed.mkdir(mode=0o500)
    assert move(config, closed / "Music") == 1
    (tmp_path / "old" / "Tracks").chmod(0o500)
    assert move(config, tmp_path / "new") == 1
    (tmp_path / "old" / "Tracks").chmod(0o700)
    assert not (tmp_path / "new").exists()
    assert_complete(config)


def test_places_that_are_none(tmp_path: Path) -> None:
    config, old = make(tmp_path), tmp_path / "old"
    (tmp_path / "used" / "Tracks").mkdir(parents=True)
    (tmp_path / "used" / "Tracks" / "a.mp3").write_text("other")
    wrong = (old, old / "Tracks", old / "Tracks" / "x", old / "Playlists" / "x", tmp_path / "state" / "x")
    for folder in (*wrong, tmp_path / "used"):
        assert move(config, folder) == 2, folder
        assert in_use(config) == old
    assert_complete(config)


def test_disk_pulled_out(tmp_path: Path, target: Path, disk: Disk) -> None:
    """
    The new one before the config changed; the old one is still in use then.

    It does not begin anew in the empty mount point.
    """
    config = make(tmp_path)
    break_off(config, target, disk)
    assert in_use(config) == tmp_path / "old"
    away = target.with_name("away")
    target.rename(away)
    assert move(config, target) == 1
    assert not target.exists()
    away.rename(target)
    assert move(config, target) == 0
    assert_moved(config, target)


def test_new_disk_pulled_out_before_the_old_files_go(
    tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, away = make(tmp_path), target.with_name("away")
    monkeypatch.setattr(moving, "tell_players", lambda app, plan: target.rename(away) and [])
    assert move(config, target) == 1
    assert (tmp_path / "old" / "Tracks" / "Juno Reed - Harbour.mp3").exists()
    monkeypatch.undo()
    monkeypatch.setattr(os, "sync", lambda: None, raising=False)
    away.rename(target)
    assert move(config, target) == 0
    assert_moved(config, target)


def test_another_target_while_one_has_not_ended(tmp_path: Path, target: Path, disk: Disk) -> None:
    """The message says that one may delete the folder."""
    config = make(tmp_path)
    break_off(config, target, disk)
    assert move(config, tmp_path / "third") == 2
    assert main(["-c", str(config), "library", "use", str(target)]) == 2
    assert main(["-c", str(config), "library", "move", "--give-up"]) == 0
    assert_complete(config)
    shutil.rmtree(target)
    assert_complete(config)
    assert move(config, tmp_path / "third") == 0
    assert_moved(config, tmp_path / "third")


def test_an_unfinished_line_and_a_foreign_file(tmp_path: Path, target: Path, disk: Disk) -> None:
    """A folder that is not ours is neither used nor overwritten."""
    config, name = make(tmp_path), "Juno Reed - Harbour.mp3"
    break_off(config, target, disk)
    journal = tmp_path / "state" / "library_move.jsonl"
    text = journal.read_text(encoding="utf-8")
    assert name in text
    journal.write_text('\n["/half', encoding="utf-8")
    (target / "Tracks" / name).unlink()
    (target / "Tracks" / name).write_text("something else")
    assert move(config, target) == 1
    assert (target / "Tracks" / name).read_text() == "something else"
    assert_complete(config)
    (target / "Tracks" / name).unlink()
    assert move(config, target) == 0
    assert_moved(config, target)


def test_two_names_of_one_song_stay_one_file(tmp_path: Path, target: Path) -> None:
    config, tracks = make(tmp_path), tmp_path / "old" / "Tracks"
    os.link(tracks / "Juno Reed - Harbour.mp3", tracks / "Juno Reed - Harbour (Live).mp3")
    outside = tmp_path / "elsewhere.mp3"
    outside.write_bytes(b"far")
    (tracks / "Mira Vale - Far.mp3").symlink_to(os.path.relpath(outside, tracks))
    assert move(config, target) == 0
    new = target / "Tracks"
    assert (new / "Juno Reed - Harbour.mp3").samefile(new / "Juno Reed - Harbour (Live).mp3")
    assert (new / "Mira Vale - Far.mp3").is_symlink() and (new / "Mira Vale - Far.mp3").read_bytes() == b"far"
    assert outside.read_bytes() == b"far" and not tracks.exists()


def test_a_drive_without_links(tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FAT: the playlists work, their folders stay empty, and that is said."""
    config = make(tmp_path)

    def refuse(*args: Any, **more: Any) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "link", refuse)
    monkeypatch.setattr(os, "symlink", refuse)
    assert move(config, target) == 0
    cfg = load_config(config)
    assert cfg.link_mode == "m3u" and in_use(config) == target
    for name, songs in LISTS.items():
        entries = PlaylistStore(cfg).load(name)
        assert [(cfg.playlists_dir / e.path_str).read_bytes() for e in entries] == [SONGS[s] for s in songs]
    assert not (tmp_path / "old" / "Tracks").exists()


def test_names_the_drive_does_not_take(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = make(tmp_path)
    monkeypatch.setattr(checking, "refused_names", lambda folder, names: [n for n in names if "#" in n])
    assert move(config, tmp_path / "new") == 1
    assert_complete(config)
    assert not list((tmp_path / "state").glob("library_move*"))


def test_library_in_use(tmp_path: Path) -> None:
    config = make(tmp_path)
    with library_lock(tmp_path / "state"):
        assert main(["-c", str(config), "--lock-timeout", "0", "library", "move", str(tmp_path / "new")]) == 3
    assert not (tmp_path / "new").exists()


def test_playlists_that_were_somewhere_else(tmp_path: Path, target: Path) -> None:
    """Their paths are written anew, undo leads to the new place, and so does the last list."""
    config = make(tmp_path)
    lists = tmp_path / "far" / "away" / "Lists"
    lists.parent.mkdir(parents=True)
    (tmp_path / "old" / "Playlists").rename(lists)
    text, before = config.read_text(encoding="utf-8"), json.dumps(str(tmp_path / "old" / "Playlists"))
    assert before in text
    config.write_text(text.replace(before, json.dumps(str(lists))), encoding="utf-8")
    store = PlaylistStore(load_config(config))
    for name in LISTS:
        store.save(name, store.from_here(store.load(name)))
    store.save("Mix", store.load("Mix")[:1])
    cfg = load_config(config)
    song = next(iter(SONGS))
    last_played.save(cfg.state_dir, Place((Song(1, str(cfg.tracks_dir / song), "Harbour", 5),)))
    assert move(config, target) == 0
    assert not lists.exists()
    assert main(["-c", str(config), "undo", "Mix"]) == 0
    assert_complete(config)
    last = json.loads((cfg.state_dir / "last_played.json").read_text(encoding="utf-8"))
    assert [row["path"] for row in last["songs"]] == [str(target / "Tracks" / song)]


def test_a_copy_that_is_gone_keeps_its_original(
    tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, name = make(tmp_path), "Juno Reed - Harbour.mp3"

    def lose(app: Any, plan: Any) -> list[str]:
        (target / "Tracks" / name).unlink()
        return []

    monkeypatch.setattr(moving, "tell_players", lose)
    assert move(config, target) == 0
    old = tmp_path / "old"
    assert (old / "Tracks" / name).read_bytes() == SONGS[name]
    assert [path.name for path in (old / "Tracks").iterdir()] == [name]


def test_clear_needs_a_proof(tmp_path: Path) -> None:
    """Even when it is called by mistake, without any proof it deletes nothing."""
    config = make(tmp_path)
    cfg, new = load_config(config), tmp_path / "new"
    shutil.copytree(tmp_path / "old", new)
    before = sorted((tmp_path / "old").rglob("*"))
    plan = moving.Plan(cfg.tracks_dir, cfg.playlists_dir, new / "Tracks", new / "Playlists", False)
    clearing.clear(plan, moving.Journal(cfg.state_dir))
    assert sorted((tmp_path / "old").rglob("*")) == before


def test_music_is_stopped_with_a_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    config, stopped = make(tmp_path), []

    class Player:
        preview = False

        def terminate(self) -> None:
            stopped.append(1)

    monkeypatch.setattr(afterwards, "started_players", lambda cfg: [Player()])
    assert main(["-c", str(config), "library", "move", str(tmp_path / "new")]) == 0
    assert stopped == [1] and "Play goes on" in capsys.readouterr().out


def test_player_events_know_the_new_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A window that is open all the time: covers and hearts of what plays come from the folder of the config."""
    config, asked, stopped = make(tmp_path), [], threading.Event()

    def find(cfg: MusicConfig, bus: bool) -> None:
        asked.append(cfg.tracks_dir.parent)
        if len(asked) == 1:
            assert move(config, tmp_path / "new") == 0
        else:
            stopped.set()

    monkeypatch.setattr(following, "find", find)
    monkeypatch.setattr(following, "_wait", lambda *args: None)
    list(following.follow(lambda: load_config(config), stopped))
    assert asked == [tmp_path / "old", tmp_path / "new"]


def test_progress_and_cancelling(tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The lyrics count too."""
    config, told, now = make(tmp_path), [], iter(range(10_000))
    monkeypatch.setattr(meter.time, "monotonic", lambda: float(next(now)))
    monkeypatch.setattr(meter, "MEGABYTE", 1)

    def progress(done: int, total: int, detail: str) -> None:
        told.append((done, total, detail))
        if len(told) == 4:
            raise JobCancelled("Cancelled.")

    with pytest.raises(JobCancelled):
        moving.move(load_config(config), target, progress=progress)
    assert_complete(config)
    assert in_use(config) == tmp_path / "old"
    moving.move(load_config(config), target, progress=progress)
    assert_moved(config, target)
    done, total, detail = told[-1]
    assert done == total and detail.startswith(f"{len(SONGS) + 1} files ready")
    assert [row[0] for row in told[4:]] == sorted(row[0] for row in told[4:])
    assert any("left" in row[2] for row in told)


def test_an_old_file_that_is_open_elsewhere(
    tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    Windows does not delete it then: the others go, and the same command deletes it later.

    It has moved, and says what is left.
    """
    config, name, real = make(tmp_path), "Juno Reed - Harbour.mp3", clearing.remove
    song = tmp_path / "old" / "Tracks" / name

    def refuse(path: Path) -> None:
        if path == song:
            raise FileInUseError(f"{path} is open")
        real(path)

    monkeypatch.setattr(clearing, "remove", refuse)
    assert main(["-c", str(config), "library", "move", str(target)]) == 0
    assert "same command" in capsys.readouterr().out
    assert in_use(config) == target
    assert [path.name for path in song.parent.iterdir()] == [name]
    assert_complete(config)
    monkeypatch.setattr(clearing, "remove", real)
    assert move(config, target) == 0
    assert_moved(config, target)


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere an open file can be deleted")
def test_an_old_file_that_is_really_open(tmp_path: Path) -> None:
    config, target = make(tmp_path), tmp_path / "new"
    song = tmp_path / "old" / "Tracks" / "Juno Reed - Harbour.mp3"
    with song.open("rb"):
        assert move(config, target) == 0
        assert in_use(config) == target
        assert_complete(config)
        assert [path.name for path in song.parent.iterdir()] == [song.name]
    assert move(config, target) == 0
    assert_moved(config, target)


def test_an_empty_copy_is_none(tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The last look before a deletion: whatever has become of the copy since it was compared."""
    config, names = make(tmp_path), list(SONGS)

    def spoil(app: Any, plan: Any) -> list[str]:
        for name in names[:2]:
            (target / "Tracks" / name).unlink()
        (target / "Tracks" / names[0]).touch()
        (target / "Tracks" / names[1]).mkdir()
        return []

    monkeypatch.setattr(moving, "tell_players", spoil)
    assert move(config, target) == 0
    for name in names[:2]:
        assert (tmp_path / "old" / "Tracks" / name).read_bytes() == SONGS[name]
    assert not (tmp_path / "old" / "Tracks" / names[2]).exists()


def test_the_config_is_on_the_drive_before_anything_is_deleted(
    tmp_path: Path, target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, done, clear = make(tmp_path), [], clearing.clear

    def cleared(*args: Any) -> Any:
        done.append("cleared")
        return clear(*args)

    monkeypatch.setattr(moving, "settle_all", lambda *files: done.append((in_use(config).name, *files)))
    monkeypatch.setattr(moving, "clear", cleared)
    assert move(config, target) == 0
    assert done == [("old",), (target.name, config), "cleared"]

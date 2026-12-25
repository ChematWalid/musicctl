"""`musicctl library show`, `use` and `add`: which folders are taken, and what happens to the files in them."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import ID3, TIT2, TPE1

from musicctl.cli import main
from musicctl.core import copying
from musicctl.core.config import MusicConfig, load_config
from musicctl.errors import FileInUseError
from musicctl.ops.library import adding
from musicctl.platform.links import no_symlinks
from tests.conftest import closed, second_drive

type Run = Callable[..., tuple[int, dict[str, Any]]]


@pytest.fixture
def run(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command with `--json`; returns the exit code and `data`."""

    def call(*args: str) -> tuple[int, dict[str, Any]]:
        capsys.readouterr()
        code = main(["-c", str(sandbox / "config.toml"), "--json", *args])
        return code, json.loads(capsys.readouterr().out).get("data") or {}

    return call


def song(path: Path, artist: str = "", title: str = "", sound: bytes = b"sound") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if artist:
        tags = ID3()
        tags.add(TPE1(encoding=3, text=artist))
        tags.add(TIT2(encoding=3, text=title))
        tags.save(path)
    with path.open("ab") as file:
        file.write(sound)
    os.utime(path, ns=(1_600_000_000_000_000_000,) * 2)
    return path


@pytest.fixture
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Songs as other programs keep them: Artist/Album/Song. The library has one of them already."""
    root = tmp_path_factory.mktemp("mine")
    album = root / "Juno Reed" / "Harbour"
    song(album / "01.mp3", "Juno Reed", "Tide")
    (album / "01.lrc").write_text("[00:01.00]water")
    song(album / "02.mp3", "\u0645\u064a\u0631\u0627", "\u0628\u062d\u0631")
    song(root / "again" / "copy.mp3", "Juno Reed", "Tide", b"another recording")
    song(root / "Alpha.mp3", "Alpha", "One")
    song(root / "a" / "Track 1.flac", sound=b"first")
    song(root / "b" / "Track 1.flac", sound=b"second")
    (root / "cover.jpg").write_text("picture")
    return root


def content(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file()
    }


NEW = {
    "Juno Reed - Tide.mp3",
    "Juno Reed - Tide.lrc",
    "\u0645\u064a\u0631\u0627 - \u0628\u062d\u0631.mp3",
    "Track 1.flac",
    "Track 1 (2).flac",
}


@pytest.mark.parametrize("how", [(), ("--copy",), ("--link",)])
def test_add_leaves_the_folder_as_it_is(
    run: Run, cfg: MusicConfig, folder: Path, how: tuple[str, ...]
) -> None:
    """A second time adds nothing."""
    before, had = content(folder), set(os.listdir(cfg.tracks_dir))
    code, data = run("-n", "library", "add", str(folder), *how)
    assert (code, data["found"], data["added"], len(data["doubles"])) == (0, 6, 4, 2)
    assert set(os.listdir(cfg.tracks_dir)) == had
    code, data = run("library", "add", str(folder), *how)
    assert (code, data["added"], len(data["doubles"]), data["lyrics"], data["failed"]) == (0, 4, 2, 1, [])
    assert set(os.listdir(cfg.tracks_dir)) - had == NEW
    assert content(folder) == before
    assert (cfg.tracks_dir / "Juno Reed - Tide.mp3").stat().st_mtime_ns == 1_600_000_000_000_000_000
    assert run("library", "add", str(folder), *how)[1]["added"] == 0


@pytest.mark.parametrize("words", [("add", "--copy", "--"), ("add", "--copy"), ("--copy", "add"), ("add",)])
def test_an_option_may_stand_before_the_folder(run: Run, folder: Path, words: tuple[str, ...]) -> None:
    """The GUI sends the first line. A Python older than the one that pyproject.toml asks for refuses it."""
    code, data = run("library", *words, str(folder))
    assert (code, data["added"]) == (0, 4)


def test_add_and_move(run: Run, cfg: MusicConfig, folder: Path) -> None:
    """What the library has in another recording is not the same file: it stays."""
    code, data = run("library", "add", str(folder), "--move")
    assert (code, data["added"]) == (0, 4)
    assert set(os.listdir(cfg.tracks_dir)) >= NEW
    assert set(content(folder)) == {"cover.jpg", "Alpha.mp3", "again/copy.mp3"}


def test_add_and_move_from_another_drive(run: Run, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    with second_drive(cfg.tracks_dir) as root:
        good, bad = song(root / "good.mp3", sound=b"good"), song(root / "bad.mp3", sound=b"bad")
        write = copying._write

        def damaged(source: Path, part: Path, tick: copying.Tick) -> bytes:
            found = write(source, part, tick)
            if source == bad:
                part.write_bytes(b"xxx")
            return found

        monkeypatch.setattr(copying, "_write", damaged)
        code, data = run("library", "add", str(root), "--move")
        assert (code, data["added"], len(data["failed"])) == (1, 1, 1)
        assert bad.read_bytes() == b"bad" and not good.exists()
        assert (cfg.tracks_dir / "good.mp3").read_bytes() == b"good"
        assert not (cfg.tracks_dir / "bad.mp3").exists()


def test_a_folder_without_rights_is_named(run: Run, cfg: MusicConfig) -> None:
    with closed(cfg.tracks_dir):
        assert "cannot be changed" in run("library")[1]["songs"]["problem"]
    assert not run("library")[1]["songs"]["problem"]


def test_a_move_that_broke_off_before_the_old_file_went(run: Run, cfg: MusicConfig, tmp_path: Path) -> None:
    left = song(tmp_path / "mine" / "Song.mp3", sound=b"mine")
    os.link(left, cfg.tracks_dir / "Song.mp3")
    assert run("library", "add", str(left.parent), "--move")[0] == 0
    assert not left.exists() and (cfg.tracks_dir / "Song.mp3").read_bytes() == b"mine"


@pytest.mark.skipif(bool(no_symlinks()), reason="this user may not make symbolic links")
def test_a_relative_link_can_be_linked(run: Run, cfg: MusicConfig, tmp_path: Path) -> None:
    song(tmp_path / "real" / "x.mp3", "Foo", "Baz")
    (tmp_path / "dl").mkdir()
    (tmp_path / "dl" / "Foo - Baz.mp3").symlink_to(Path("..", "real", "x.mp3"))
    assert run("library", "add", str(tmp_path / "dl"), "--link")[0] == 0
    assert (cfg.tracks_dir / "Foo - Baz.mp3").is_file()


def test_a_file_that_the_library_links_to_is_not_deleted(run: Run, cfg: MusicConfig, tmp_path: Path) -> None:
    used = song(tmp_path / "mine" / "Song.mp3", sound=b"mine")
    (cfg.tracks_dir / "Song.mp3").symlink_to(used)
    assert run("library", "add", str(used.parent), "--move")[0] == 0
    assert (cfg.tracks_dir / "Song.mp3").read_bytes() == b"mine"


def test_add_refuses(run: Run, cfg: MusicConfig, sandbox: Path) -> None:
    assert run("library", "add", str(sandbox / "nowhere"))[0] == 2
    assert run("library", "add", str(cfg.tracks_dir))[0] == 2
    (sandbox / "mine").mkdir()
    cfg.tracks_dir.rename(sandbox / "unplugged")
    assert run("library", "add", str(sandbox / "mine"))[0] == 1
    assert not cfg.tracks_dir.exists()


def test_show(run: Run, cfg: MusicConfig, sandbox: Path) -> None:
    """Links take no space."""
    assert run("add", str(cfg.tracks_dir / "Alpha - One.mp3"), "-p", "Mix")[0] == 0
    code, data = run("library")
    assert code == 0 and data["unfinished_move"] is None
    songs, playlists = data["songs"], data["playlists"]
    assert (songs["items"], songs["path"], songs["problem"]) == (4, str(cfg.tracks_dir), "")
    assert songs["size"] == sum(p.stat().st_size for p in cfg.tracks_dir.iterdir()) and songs["free"] > 0
    assert playlists["items"] == 1
    assert playlists["size"] == (cfg.playlists_dir / "Mix.m3u8").stat().st_size
    cfg.tracks_dir.rename(sandbox / "unplugged")
    assert "disk" in run("library")[1]["songs"]["problem"]


def test_use(run: Run, cfg: MusicConfig, sandbox: Path) -> None:
    """What was used before is not touched."""
    config, empty, other = sandbox / "config.toml", sandbox / "empty", sandbox / "other"
    empty.mkdir()
    song(other / "Tracks" / "Juno Reed - Tide.mp3")
    song(sandbox / "full" / "x.mp3")
    for wrong in ("nowhere", "full", "Tracks", "Playlists/x", "state", "config.toml"):
        assert run("library", "use", str(sandbox / wrong))[0] == 2, wrong
    assert run("-n", "library", "use", str(empty))[0] == 0
    assert load_config(config).tracks_dir == cfg.tracks_dir and not list(empty.iterdir())
    code, data = run("library", "use", str(other))
    assert (code, data["songs"]["items"]) == (0, 1)
    assert load_config(config).playlists_dir == other / "Playlists"
    assert run("library", "use", str(empty))[1]["songs"]["items"] == 0
    assert len(list(cfg.tracks_dir.iterdir())) == 4


def test_use_does_not_begin_anew_where_a_disk_is_missing(run: Run, cfg: MusicConfig, sandbox: Path) -> None:
    cfg.tracks_dir.rename(sandbox / "unplugged")
    assert run("setup", "--folder", str(sandbox))[0] == 1
    assert not cfg.tracks_dir.exists()


def test_arguments_that_do_not_fit(run: Run) -> None:
    for words in (
        ("use",),
        ("move", "x", "--copy"),
        ("add", "x", "--give-up"),
        ("move", "--give-up"),
        ("show", "x"),
    ):
        assert run("library", *words)[0] == 2, words


def test_the_word_still_begins_a_query(run: Run) -> None:
    assert run("library", "where", "artist:alpha")[1] == run("query", "library | where artist:alpha")[1]


def test_names_are_on_the_drive_before_a_source_goes(
    run: Run, cfg: MusicConfig, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Else a power cut could keep the deletion and lose the new name. The lyrics too."""
    done: list[str] = []
    place, remove = copying.place, adding.remove

    def named(part: Path, target: Path, again: bool = False) -> None:
        place(part, target, again)
        done.append("named")

    def removed(path: Path) -> None:
        remove(path)
        done.append(f"removed {path.suffix}")

    monkeypatch.setattr(copying, "place", named)
    monkeypatch.setattr(adding, "remove", removed)
    monkeypatch.setattr(adding, "settle_folder", lambda path: done.append(f"settled {path}"))
    assert run("library", "add", str(folder), "--move")[0] == 0
    settled = done.index(f"settled {cfg.tracks_dir}")
    assert done[:settled] == ["named"] * 5
    assert sorted(done[settled + 1 :]) == ["removed .flac"] * 2 + ["removed .lrc"] + ["removed .mp3"] * 2


def test_a_source_that_is_open_elsewhere(
    run: Run, cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = (
        song(tmp_path / "mine" / "A.mp3", sound=b"a"),
        song(tmp_path / "mine" / "B.mp3", sound=b"b"),
    )
    real = adding.remove

    def refuse(path: Path) -> None:
        if path == first:
            raise FileInUseError(f"{path} is open")
        real(path)

    monkeypatch.setattr(adding, "remove", refuse)
    code, data = run("library", "add", str(first.parent), "--move")
    assert (code, data["added"], len(data["failed"])) == (1, 2, 1)
    assert first.exists() and not second.exists()
    monkeypatch.setattr(adding, "remove", real)
    assert run("library", "add", str(first.parent), "--move")[0] == 0
    assert not first.exists() and (cfg.tracks_dir / "A.mp3").read_bytes() == b"a"


@pytest.mark.skipif(bool(no_symlinks()), reason="this user may not make symbolic links")
@pytest.mark.parametrize("command", [["search", "one"], ["albums"], ["artists"]])
def test_a_linked_song_whose_file_was_deleted_is_missing_and_nothing_else(
    run: Run, cfg: MusicConfig, sandbox: Path, command: list[str]
) -> None:
    before = run(*command)
    (cfg.tracks_dir / "Beta - One.mp3").symlink_to(sandbox / "gone.mp3")
    assert run(*command) == before
    assert run("doctor", "--only", "lost-links")[1]["findings"][0]["message"].endswith(
        "connected: Beta - One.mp3"
    )

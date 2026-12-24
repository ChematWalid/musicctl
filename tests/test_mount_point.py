"""The folder of the library is the place of a disk itself: without the disk it is there, and empty."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.core.config import load_config

type Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def run(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command; returns its exit code and what it printed."""

    def call(*args: str) -> tuple[int, str, str]:
        capsys.readouterr()
        code = main(["-c", str(sandbox / "config.toml"), *args])
        return code, *capsys.readouterr()

    return call


@pytest.fixture
def used(sandbox: Path, run: Run) -> Path:
    """The library after a first change."""
    assert run("like", "Alpha - One.mp3")[0] == 0
    return sandbox


def unplug(sandbox: Path, folder: str) -> None:
    (sandbox / folder).rename(sandbox / f"disk-{folder}")
    (sandbox / folder).mkdir()


def empty(folder: Path) -> None:
    for file in folder.iterdir():
        if file.is_file():
            file.unlink()


@pytest.mark.parametrize("folder", ["Tracks", "Playlists"])
@pytest.mark.parametrize(
    "words", ["list", "playlist create Mix", "sync spotify --prune-orphans", "doctor --fix", "smart refresh"]
)
def test_nothing_goes_on_with_the_empty_place_of_a_disk(
    run: Run, used: Path, folder: str, words: str
) -> None:
    unplug(used, folder)
    code, _, err = run(*words.split())
    assert code == 1 and str(used / folder) in err and "Connect its disk first." in err
    assert list((used / folder).iterdir()) == []


def test_the_folders_are_shown_with_what_is_wrong(run: Run, used: Path) -> None:
    unplug(used, "Tracks")
    code, out, _ = run("--json", "library")
    assert code == 0 and "disk first" in json.loads(out)["data"]["songs"]["problem"]


def test_everything_is_back_with_the_disk(run: Run, used: Path) -> None:
    unplug(used, "Tracks")
    assert run("list")[0] == 1
    (used / "Tracks").rmdir()
    (used / "disk-Tracks").rename(used / "Tracks")
    assert run("list")[0] == 0


def test_who_emptied_the_folder_just_goes_on(run: Run, used: Path) -> None:
    empty(used / "Tracks")
    empty(used / "Playlists")
    assert run("list")[0] == 0
    assert run("playlist", "create", "Mix")[0] == 0


def test_who_made_the_folder_anew_says_so_once(run: Run, used: Path) -> None:
    unplug(used, "Tracks")
    assert json.loads(run("--json", "list")[1])["error"]["action"] == "keep_library"
    assert run("-n", "library", "keep")[0] == 0
    assert run("list")[0] == 1, "a dry run changes nothing"
    assert run("library", "keep")[0] == 0
    assert run("list")[0] == 0 and run("list")[0] == 0


@pytest.mark.parametrize(("said", "code"), [("n", 1), ("y", 0)])
def test_a_terminal_asks_before_the_empty_folder_is_used(
    run: Run, used: Path, monkeypatch: pytest.MonkeyPatch, said: str, code: int
) -> None:
    unplug(used, "Tracks")
    asked: list[str] = []

    def answer(text: str) -> str:
        asked.append(text)
        return said

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", answer)
    assert run("library", "keep")[0] == code
    assert "downloads the songs again" in asked[0] and "Nothing is changed on the disk" in asked[0]
    assert run("list")[0] == int(said == "n")


def test_nobody_is_asked_when_nothing_begins_anew(
    run: Run, used: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("asked"))
    assert used and run("library", "keep")[0] == 0


def test_a_missing_folder_cannot_be_kept(run: Run, used: Path) -> None:
    (used / "Tracks").rename(used / "away")
    assert run("library", "keep")[0] == 1
    assert not (used / "Tracks").exists()


def test_another_disk_with_songs_is_the_library(run: Run, used: Path) -> None:
    unplug(used, "Tracks")
    (used / "Tracks" / "New - Song.mp3").write_bytes(b"ID3")
    assert run("like", "New - Song.mp3")[0] == 0
    empty(used / "Tracks")
    assert run("list")[0] == 0


def test_songs_that_were_only_added_are_known_too(run: Run, sandbox: Path) -> None:
    (sandbox / "from").mkdir()
    (sandbox / "from" / "New - Song.mp3").write_bytes(b"ID3")
    assert run("library", "add", str(sandbox / "from"))[0] == 0
    unplug(sandbox, "Tracks")
    assert run("list")[0] == 1


def test_a_library_that_was_never_filled_is_no_missing_disk(run: Run, sandbox: Path) -> None:
    empty(sandbox / "Tracks")
    assert run("list")[0] == 0
    unplug(sandbox, "Tracks")
    assert run("list")[0] == 0


def test_a_damaged_note_stops_nothing(run: Run, used: Path) -> None:
    note = load_config(used / "config.toml").state_dir / "library_folders.json"
    for text in ("{", "[]"):
        note.write_text(text)
        assert run("like", "Beta - Two.mp3")[0] == 0
    assert json.loads(note.read_text())

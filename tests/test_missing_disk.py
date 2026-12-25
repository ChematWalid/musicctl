"""A library whose disk is gone: every command says so, and nothing is made where the disk belongs."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.commands.base import commands_by_name
from musicctl.core.config import load_config
from musicctl.errors import MusicctlError
from musicctl.ops.library.folders import refuse_missing

type Run = Callable[..., tuple[int, str, str]]

WORK_WITHOUT_SONGS = {
    "activity", "auth", "completion", "config", "doctor", "history", "library", "phone", "player",
    "plugins", "query", "restore", "scrobble", "serve", "setup", "theme", "timer", "update", "watch",
}  # fmt: skip


@pytest.fixture
def run(sandbox: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> Run:
    """Runs a command in the sandbox; returns its exit code and what it printed."""
    monkeypatch.chdir(sandbox)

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


def unplug(sandbox: Path, *folders: str) -> set[Path]:
    for folder in folders:
        (sandbox / folder).rename(sandbox / f"away-{folder}")
    return places(sandbox)


def places(sandbox: Path) -> set[Path]:
    return {path for path in sandbox.rglob("*") if sandbox / "state" not in path.parents}


@pytest.mark.parametrize("gone", [("Tracks", "Playlists"), ("Tracks",), ("Playlists",)])
@pytest.mark.parametrize(
    "words",
    [
        "playlist create Mix",
        "list",
        "list Liked",
        "like Beta",
        "undo",
        "stats",
        "search Alpha",
        "smart refresh",
        "players sync",
        "recommend",
        "backup",
        "library where artist=Alpha | add Mix",
        "list Liked | add Mix",
        "--dry-run playlist create Mix",
    ],
)
def test_a_command_says_that_the_disk_is_gone_and_makes_nothing(
    run: Run, used: Path, gone: tuple[str, ...], words: str
) -> None:
    before = unplug(used, *gone)
    pins = (used / "state" / "local_additions.json").read_bytes()
    args = [words] if "|" in words else words.split()
    code, _, err = run(*args)
    assert code == 1
    assert f"{used / gone[0]}. Connect its disk first." in err
    assert places(used) == before
    assert (used / "state" / "local_additions.json").read_bytes() == pins


def test_everything_is_back_with_the_disk(run: Run, used: Path) -> None:
    unplug(used, "Tracks", "Playlists")
    assert run("playlist", "create", "Mix")[0] == 1
    for folder in ("Tracks", "Playlists"):
        (used / f"away-{folder}").rename(used / folder)
    code, out, _ = run("list")
    assert code == 0 and "Liked" in out


@pytest.mark.parametrize(
    "words", ["library", "config show", "players list", "activity", "history", "plugins"]
)
def test_what_helps_to_repair_still_works(run: Run, used: Path, words: str) -> None:
    unplug(used, "Tracks", "Playlists")
    assert run(*words.split())[0] == 0


@pytest.mark.parametrize("gone", [("Tracks", "Playlists"), ("Tracks",), ("Playlists",)])
def test_a_repair_changes_nothing_without_the_disk(run: Run, used: Path, gone: tuple[str, ...]) -> None:
    before = unplug(used, *gone)
    pins = (used / "state" / "local_additions.json").read_bytes()
    code, _, err = run("doctor", "--fix")
    assert code == 1 and "Connect its disk first." in err
    assert "disk first" not in run("doctor")[2]
    assert places(used) == before
    assert (used / "state" / "local_additions.json").read_bytes() == pins


def test_a_program_gets_the_reason_and_the_way_to_the_folders(run: Run, used: Path) -> None:
    unplug(used, "Tracks", "Playlists")
    answer = json.loads(run("--json", "list")[1])
    assert not answer["ok"] and answer["error"]["action"] == "connect_disk"


def test_a_new_command_needs_the_folders_unless_it_is_said_here() -> None:
    always = {spec.name for spec in commands_by_name().values() if spec.without_library == ("*",)}
    assert always == WORK_WITHOUT_SONGS


def test_the_first_playlist_makes_its_folder(run: Run, sandbox: Path) -> None:
    (sandbox / "Playlists").rmdir()
    assert run("playlist", "create", "Mix")[0] == 0
    assert (sandbox / "Playlists" / "Mix.m3u8").is_file()


def test_folders_that_nobody_chose_are_made(run: Run, sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("musicctl.core.config.folders.TRACKS", (sandbox / "own" / "Tracks").as_posix())
    monkeypatch.setattr("musicctl.core.config.folders.PLAYLISTS", (sandbox / "own" / "Playlists").as_posix())
    config = sandbox / "config.toml"
    config.write_text(f'[paths]\nstate_dir = "{(sandbox / "state").as_posix()}"\n', encoding="utf-8")
    assert run("playlist", "create", "Mix")[0] == 0
    assert (sandbox / "own" / "Playlists" / "Mix.m3u8").is_file()


def test_a_folder_chosen_for_the_playlists_alone_is_not_made_anew(used: Path) -> None:
    cfg = load_config(used / "config.toml")
    only = dict(cfg.raw["paths"])
    del only["tracks_dir"]
    (used / "Playlists").rename(used / "away")
    changed = replace(cfg, raw={**cfg.raw, "paths": only})
    with pytest.raises(MusicctlError, match="playlists is not there"):
        refuse_missing(changed)


def test_a_new_configuration_brings_its_folders(sandbox: Path, run: Run) -> None:
    """They are named in it, so later they are only missing when their disk is."""
    config = sandbox / "config.toml"
    config.unlink()
    assert run("config", "init")[0] == 0
    cfg = load_config(config)
    assert cfg.tracks_dir.is_dir() and cfg.playlists_dir.is_dir()
    assert run("playlist", "create", "Mix")[0] == 0

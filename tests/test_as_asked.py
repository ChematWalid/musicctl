"""Commands do what they were asked, or say that they do not: no option is dropped, and a try changes nothing."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.commands import config_cmd
from musicctl.core.config import MusicConfig
from musicctl.core.manifest import load_manifest, pin_track
from musicctl.platform.links import no_symlinks
from musicctl.query import sources
from tests.conftest import on_linux
from tests.test_audio_duplicates import save
from tests.test_dry_runs import tree

type Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def run(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> Run:
    """Runs a command on a library with the playlist Mix; returns its exit code and what it printed."""
    save(cfg, "Mix", "Alpha - One.mp3", "Beta - Two.mp3")
    monkeypatch.chdir(cfg.tracks_dir.parent)

    def call(*args: str) -> tuple[int, str, str]:
        capsys.readouterr()
        try:
            code = main(["-c", str(cfg.path), *args])
        except SystemExit as exc:
            code = int(exc.code or 0)
        return code, *capsys.readouterr()

    return call


def data(answer: tuple[int, str, str]) -> Any:
    return json.loads(answer[1])["data"]


def names(cfg: MusicConfig, playlist: str) -> str:
    return (cfg.playlists_dir / f"{playlist}.m3u8").read_text(encoding="utf-8")


@pytest.mark.skipif(bool(no_symlinks()), reason="this user may not make symbolic links")
@pytest.mark.parametrize("mode", ["hardlink", "symlink"])
def test_the_repair_waits_for_a_disk_that_is_not_connected(
    run: Run, cfg: MusicConfig, sandbox: Path, mode: str
) -> None:
    assert cfg.path
    cfg.path.write_text(cfg.path.read_text().replace('"hardlink"', f'"{mode}"'))
    disk = sandbox / "disk"
    disk.mkdir()
    (disk / "Far - Away.mp3").write_bytes(b"far")
    (cfg.tracks_dir / "Far - Away.mp3").symlink_to(disk / "Far - Away.mp3")
    assert run("add", "Tracks/Far - Away.mp3", "-p", "Mix")[0] == 0
    link = cfg.playlists_dir / "Mix" / "Far - Away.mp3"
    assert link.exists()
    before, pins = names(cfg, "Mix"), load_manifest(cfg.state_dir)
    disk.rename(sandbox / "unplugged")
    checks = ("--only", "playlist-entries", "playlist-links", "pins")
    assert data(run("--json", "doctor", *checks))["findings"] == []
    assert run("doctor", "--fix", *checks)[0] == 0
    assert (names(cfg, "Mix"), load_manifest(cfg.state_dir)) == (before, pins)
    assert run("add", "Tracks/Gamma - Three.mp3", "-p", "Mix")[0] == 0
    (sandbox / "unplugged").rename(disk)
    assert link.exists() and "Far - Away.mp3" in names(cfg, "Mix")


def test_a_new_computer_has_no_fault(tmp_path: Path) -> None:
    config = tmp_path / "new.toml"
    config.write_text("")
    assert main(["-c", str(config), "doctor", "--only", "playlist-entries"]) == 0


@pytest.mark.parametrize(
    "words",
    [
        ("unpin", "Mix", "Alpha - One.mp3"),
        ("config", "edit"),
        ("completion", "zsh", "--install"),
        ("lyrics", "plugin"),
        ("auth", "ytmusic", "--headers-file", "config.toml"),
        ("auth", "ytmusic", "--finish", "x"),
        ("auth", "spotify", "--start"),
        ("auth", "lastfm", "--finish"),
    ],
    ids=" ".join,
)
def test_a_try_changes_nothing(
    run: Run, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, words: tuple[str, ...]
) -> None:
    pin_track(cfg.state_dir, "Mix", "Alpha - One.mp3", "Alpha - One", 1)
    monkeypatch.setenv("VISUAL", sys.executable)
    started: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *args, **_: started.append(args))
    root, home = cfg.tracks_dir.parent, Path.home()
    before = tree(root), tree(home)
    code, _out, err = run("--dry-run", *words)
    assert (tree(root), tree(home)) == before
    assert not started
    assert code == 0 or "Nothing was changed" in err


def test_a_try_makes_no_configuration(run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old, new = tmp_path / "old.toml", tmp_path / "new" / "config.toml"
    old.write_text("")
    monkeypatch.setattr(config_cmd, "LEGACY_CONFIG_PATH", old)
    monkeypatch.setattr(config_cmd, "DEFAULT_CONFIG_PATH", new)
    assert run("-n", "config", "migrate")[0] == 0
    assert run("-n", "-c", str(new), "config", "init")[0] == 0
    assert not new.parent.exists()
    assert not (Path.home() / "Music").exists()


@on_linux("a script stands in for the editor")
def test_the_editor_may_have_options_and_the_folder_may_be_missing(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    editor, new = tmp_path / "my editor", tmp_path / "new" / "config.toml"
    editor.write_text('#!/bin/sh\n[ "$1" = -f ] && shift\necho "# mine" > "$1"\n')
    editor.chmod(0o755)
    for wanted in (f"'{editor}' -f", str(editor)):
        monkeypatch.setenv("VISUAL", wanted)
        assert run("-c", str(new), "config", "edit") == (0, "", "")
        assert new.read_text() == "# mine\n"
        new.unlink()
        new.parent.rmdir()


@pytest.mark.parametrize(
    "words",
    [
        ("add", "Tracks/Gamma - Three.mp3", "--from-playlist", "Mix", "-p", "New"),
        ("add", "x", "--yt", "--no-fallback-yt", "-p", "New"),
        ("recommend", "--daily", "--save", "New"),
        ("recommend", "days", "--save", "New"),
        ("recommend", "last", "-p", "New"),
        ("recommend", "--from", "Mix", "-p", "New", "--at", "wrong"),
        ("recommend", "--from", "Mix", "--size", "0"),
        ("history", "--limit", "0"),
        ("history", "--limit", "-3"),
        ("list", "Mix", "--names"),
        ("list", "--names", "--where", "genre:rap"),
        ("setup", "--programs", "--genres", "Jazz"),
        ("completion", "tcsh", "--install"),
        ("slice", "Mix", "New", "--random", "-3"),
        ("add", "nowhere/../gone.mp3", "-p", "New"),
        ("add", "/nowhere/Juno Reed - Harbour", "-p", "New"),
        ("add", "./Tracks", "-p", "New"),
        ("-n", "add", "gone.mp3", "-p", "New"),
    ],
    ids=" ".join,
)
def test_what_does_not_fit_is_refused(
    run: Run, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, words: tuple[str, ...]
) -> None:
    def ask(*_: object, **__: object) -> None:
        pytest.fail("it began all the same")

    monkeypatch.setattr(sources, "fetch_recommendations", ask)
    monkeypatch.setattr("musicctl.commands.recommend_daily.fetch_recommendations", ask)
    before = tree(cfg.playlists_dir)
    assert run(*words)[0] == 2
    assert tree(cfg.playlists_dir) == before


def test_a_slice_of_nothing_empties_no_playlist(run: Run, cfg: MusicConfig) -> None:
    save(cfg, "Old", "Gamma - Three.mp3")
    code, _out, err = run("slice", "Mix", "Old", "--range", "90:99")
    assert code == 2 and "Nothing was changed" in err
    assert "Gamma - Three.mp3" in names(cfg, "Old")


def test_names_follow_the_options_for_playlists(run: Run, cfg: MusicConfig) -> None:
    save(cfg, "Zoo", "Gamma - Three.mp3")
    assert run("list", "--names")[1] == "Mix\nZoo\n"
    assert run("list", "--names", "--reverse")[1] == "Zoo\nMix\n"
    assert run("list", "--names", "--kind", "smart")[1] == ""


@pytest.mark.parametrize(
    ("words", "key"),
    [
        (("list", "--names"), None),
        (("sync", "--status"), "songs"),
        (("export", "Mix", "-o", "-"), "text"),
        (("theme", "export", "Black", "-o", "-"), "text"),
        (("completion", "zsh"), "text"),
    ],
    ids=["names", "status", "export", "theme", "completion"],
)
def test_json_is_one_object(run: Run, words: tuple[str, ...], key: str | None) -> None:
    found = data(run("--json", *words))
    assert found == ["Mix"] if key is None else found[key]


def test_a_player_that_was_named_and_got_nothing_is_an_error(run: Run) -> None:
    code, _out, err = run("players", "sync", "--only", "folder")
    assert code == 1 and "sinks.folder.dir is needed" in err
    assert run("players", "sync", "--only", "device")[0] == 1
    assert run("players", "sync")[0] == 0


def test_a_misspelled_link_mode_is_found(run: Run, cfg: MusicConfig) -> None:
    assert cfg.path
    cfg.path.write_text(cfg.path.read_text().replace('"hardlink"', '"hard-link"'))
    [found] = data(run("--json", "doctor", "--only", "playlist-links"))["findings"]
    assert "'hard-link'" in found["message"]


def test_songs_without_tags_are_music(run: Run) -> None:
    _code, _out, err = run("albums")
    assert "No song has an album in its tags." in err


def test_another_library_is_tried_without_an_alarm(run: Run, sandbox: Path) -> None:
    folder = sandbox / "another"
    code, out, _err = run("-n", "setup", "--folder", str(folder))
    assert code == 0 and f"Would use {folder}" in out and "Connect its disk" not in out
    assert not folder.exists()


@pytest.mark.parametrize("words", [("completion", "zsh"), ("theme", "list")], ids=["much", "little"])
def test_a_reader_that_left_gets_no_traceback(cfg: MusicConfig, words: tuple[str, ...]) -> None:
    reader, writer = os.pipe()
    os.close(reader)
    try:
        done = subprocess.run(
            [sys.executable, "-m", "musicctl", "-c", str(cfg.path), *words],
            cwd=Path(__file__).parent.parent,
            stdout=writer,
            stderr=subprocess.PIPE,
            check=False,
        )
    finally:
        os.close(writer)
    assert (done.returncode, done.stderr) == (1, b"")


def test_without_any_output_a_command_does_its_work(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "stdout", None)
    assert main(["-c", str(cfg.path), "playlist", "create", "New"]) == 0
    assert (cfg.playlists_dir / "New.m3u8").is_file()


def test_all_lines_of_the_lyrics(run: Run, cfg: MusicConfig) -> None:
    lines = [f"line {number}" for number in range(20)]
    (cfg.tracks_dir / "Alpha - One.lrc").write_text(
        "\n".join(f"[00:{n:02d}.00]{it}" for n, it in enumerate(lines))
    )
    assert "line 19" not in run("show", "Alpha - One.mp3")[1]
    assert "line 19" in run("show", "Alpha - One.mp3", "--lines", "0")[1]

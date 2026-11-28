"""End-to-end CLI tests against the sandbox library (no network)."""

from __future__ import annotations

import fcntl
import json
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.errors import EXIT_BUSY


def _run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


def _local_add(sandbox: Path, playlist: str, stem: str, *extra: str) -> int:
    track = sandbox / "Tracks" / f"{stem}.mp3"
    return _run(sandbox, "add", str(track), "-p", playlist, "--no-refresh", *extra)


def test_add_local_file_and_list_json(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _local_add(sandbox, "Liked", "Alpha - One") == 0
    capsys.readouterr()
    assert _run(sandbox, "list", "Liked", "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert "Alpha - One" in json.dumps(out)


def test_global_flags_work_before_the_command(sandbox: Path) -> None:
    track = sandbox / "Tracks" / "Alpha - One.mp3"
    code = main(["-c", str(sandbox / "config.toml"), "--dry-run", "add", str(track), "-p", "Liked"])
    assert code == 0
    assert not (sandbox / "Playlists" / "Liked.m3u8").exists()


def test_mutating_command_reports_busy_library(sandbox: Path) -> None:
    state = sandbox / "state"
    state.mkdir()
    with (state / "sync.lock").open("a+") as other:
        fcntl.flock(other.fileno(), fcntl.LOCK_EX)
        assert _local_add(sandbox, "Liked", "Alpha - One", "--lock-timeout", "0.2") == EXIT_BUSY


def test_dedupe_and_diff(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for stem in ("Alpha - One", "Beta - Two"):
        _local_add(sandbox, "A", stem)
    _local_add(sandbox, "A", "Alpha - One", "--force")
    _local_add(sandbox, "B", "Beta - Two")
    assert _run(sandbox, "dedupe", "A", "--no-refresh") == 0
    lines = (sandbox / "Playlists" / "A.m3u8").read_text().splitlines()
    assert sum(1 for line in lines if line.endswith("Alpha - One.mp3")) == 1
    capsys.readouterr()
    assert _run(sandbox, "diff", "A", "B", "--json") == 0
    diff = json.loads(capsys.readouterr().out)
    assert "Beta - Two.mp3" in json.dumps(diff)


def test_config_flag_after_the_command_is_honoured(sandbox: Path) -> None:
    track = sandbox / "Tracks" / "Alpha - One.mp3"
    code = main(["add", str(track), "-p", "Liked", "--no-refresh", "-c", str(sandbox / "config.toml")])
    assert code == 0
    assert (sandbox / "Playlists" / "Liked.m3u8").is_file()


def test_add_detects_duplicate_with_differently_cased_playlist_name(
    sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _local_add(sandbox, "Liked", "Alpha - One")
    capsys.readouterr()
    track = sandbox / "Tracks" / "Alpha - One.mp3"
    assert _run(sandbox, "add", str(track), "-p", "liked", "--no-refresh", "--json") == 0
    result = json.loads(capsys.readouterr().out)["results"][0]
    assert result == {"playlist": "Liked", "status": "skipped", "position": 1}

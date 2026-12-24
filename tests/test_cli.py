"""End-to-end CLI tests against the sandbox library (no network)."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from musicctl import __version__
from musicctl.cli import main
from musicctl.errors import EXIT_BUSY
from musicctl.platform.locks import take


def _run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


def _local_add(sandbox: Path, playlist: str, stem: str, *extra: str) -> int:
    track = sandbox / "Tracks" / f"{stem}.mp3"
    return _run(sandbox, "add", str(track), "-p", playlist, "--no-refresh", *extra)


def test_add_local_file_and_list_json(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _local_add(sandbox, "Liked", "Alpha - One") == 0
    capsys.readouterr()
    assert _run(sandbox, "list", "Liked", "--json") == 0
    out = json.loads(capsys.readouterr().out)["data"]
    assert "Alpha - One" in json.dumps(out)


def test_global_flags_work_before_the_command(sandbox: Path) -> None:
    track = sandbox / "Tracks" / "Alpha - One.mp3"
    code = main(["-c", str(sandbox / "config.toml"), "--dry-run", "add", str(track), "-p", "Liked"])
    assert code == 0
    assert not (sandbox / "Playlists" / "Liked.m3u8").exists()


def test_dry_run_says_so_on_stderr(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """stdout may feed a pipe."""
    assert _local_add(sandbox, "Liked", "Alpha - One", "--dry-run") == 0
    captured = capsys.readouterr()
    assert "Dry run" in captured.err and "Dry run" not in captured.out
    _local_add(sandbox, "Liked", "Alpha - One")
    assert "Dry run" not in capsys.readouterr().err


def test_mutating_command_reports_busy_library(sandbox: Path) -> None:
    state = sandbox / "state"
    state.mkdir()
    with (state / "sync.lock").open("a+") as other:
        take(other)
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
    diff = json.loads(capsys.readouterr().out)["data"]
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
    result = json.loads(capsys.readouterr().out)["data"]["results"][0]
    assert result == {"playlist": "Liked", "status": "skipped", "position": 1}


def test_json_envelope_on_success_and_failure(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A part that failed counts, without an exception."""
    _local_add(sandbox, "Liked", "Alpha - One")
    capsys.readouterr()
    assert _run(sandbox, "list", "--json") == 0
    ok = json.loads(capsys.readouterr().out)
    assert ok["ok"] is True and ok["command"] == "list" and ok["error"] is None
    assert ok["data"][0]["name"] == "Liked" and ok["meta"]["dry_run"] is False
    assert _run(sandbox, "diff", "Liked", "Nope", "--json") == 2
    bad = json.loads(capsys.readouterr().out)
    assert bad["ok"] is False and bad["data"] is None
    assert bad["error"]["type"] == "PlaylistNotFoundError" and bad["error"]["exit_code"] == 2
    assert "Nope" in bad["error"]["message"]
    assert _run(sandbox, "rm", "Liked", "zzz", "--json") == 1
    partial = json.loads(capsys.readouterr().out)
    assert partial["ok"] is False and "zzz" in partial["meta"]["warnings"][0]
    assert partial["error"]["message"] == partial["meta"]["warnings"][-1]


def test_cli_and_gui_have_one_version() -> None:
    """A release tag must match all three."""
    root = Path(__file__).parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    gui = tomllib.loads((root / "gui" / "Cargo.toml").read_text())["package"]
    assert __version__ == project["version"] == gui["version"]


@pytest.mark.parametrize(
    ("command", "name", "said"),
    [
        ("nosuch --json", "", "nosuch"),
        ("--json list --limit x Mix", "list", "--limit"),
        ("rm --json --nosuch", "remove", "--nosuch"),
    ],
)
def test_a_wrong_argument_is_json_too(
    sandbox: Path, capsys: pytest.CaptureFixture[str], command: str, name: str, said: str
) -> None:
    assert _run(sandbox, *command.split()) == 2
    answer = json.loads(capsys.readouterr().out)
    assert (answer["ok"], answer["command"], answer["data"]) == (False, name, None)
    assert answer["error"]["type"] == "UsageError" and answer["error"]["exit_code"] == 2
    assert said in answer["error"]["message"]


def test_a_wrong_argument_without_json_is_text(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as end:
        _run(sandbox, "nosuch")
    shown = capsys.readouterr()
    assert end.value.code == 2 and shown.out == "" and "nosuch" in shown.err


@pytest.mark.parametrize(
    "command",
    [
        ["list", "Nope"],
        ["play", "Nope", "--background"],
        ["playlist", "rename", "Nope", "New"],
        ["playlist", "delete", "Nope"],
        ["export", "Nope"],
        ["merge", "Nope", "-p", "New"],
        ["shuffle", "Nope"],
    ],
)
def test_a_playlist_that_is_not_there_is_named_as_people_name_it(
    sandbox: Path, command: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(sandbox, *command) == 2
    said = capsys.readouterr().err
    assert "There is no playlist 'Nope'." in said and ".m3u8" not in said


def test_an_empty_history_says_so_in_words(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(sandbox, "history", "--source", "all") == 0
    assert "No plays are recorded yet." in capsys.readouterr().out

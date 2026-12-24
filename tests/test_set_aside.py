"""A damaged file with choices of the user: it stops what needs it, and only the user can go on without it."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.core.manifest import load_manifest

type Run = Callable[..., tuple[int, str, str]]

FILES = {
    "local_additions.json": "which songs you added",
    "favourites.json": "which playlists you keep at the top",
    "merged_files.json": "which songs were merged",
    "daily.json": "how the daily playlists were made",
}


@pytest.fixture
def run(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command; returns its exit code and what it printed."""

    def call(*args: str) -> tuple[int, str, str]:
        capsys.readouterr()
        code = main(["-c", str(sandbox / "config.toml"), *args])
        return code, *capsys.readouterr()

    return call


@pytest.fixture
def state(sandbox: Path, run: Run) -> Path:
    """The state folder after three likes, with a playlist at the top."""
    for name in ("Alpha - One.mp3", "Beta - Two.mp3", "Gamma - Three.mp3"):
        assert run("like", name)[0] == 0
    assert run("playlist", "pin", "Liked")[0] == 0
    return sandbox / "state"


def kept(state: Path, name: str) -> list[Path]:
    return list(state.glob(f"{name}.damaged-*"))


@pytest.mark.parametrize("text", ["{broken", "7"])
@pytest.mark.parametrize("name", FILES)
def test_the_check_names_it_and_only_the_user_sets_it_aside(
    run: Run, state: Path, name: str, text: str
) -> None:
    (state / name).write_text(text)
    code, out, _ = run("--json", "doctor", "--only", "state-files")
    [finding] = json.loads(out)["data"]["findings"]
    assert code == 1 and finding["action"] == "set_aside"
    assert FILES[name] in finding["message"] and str(state / name) in finding["message"]
    for harmless in (["doctor"], ["doctor", "--fix"], ["-n", "doctor", "--set-aside"], ["list"]):
        run(*harmless)
        assert (state / name).read_text() == text and kept(state, name) == []
    assert run("doctor", "--set-aside")[0] == 0
    [aside] = kept(state, name)
    assert aside.read_text() == text
    assert run("doctor", "--only", "state-files")[0] == 0


def test_the_pins_come_back_from_the_snapshots(run: Run, state: Path) -> None:
    (state / "local_additions.json").write_text("{broken")
    assert run("doctor", "--set-aside")[0] == 0
    assert [pin["file"] for pin in load_manifest(state)["Liked"]] == ["Alpha - One.mp3", "Beta - Two.mp3"]


def test_a_damaged_snapshot_is_passed_over(run: Run, state: Path) -> None:
    newest = sorted((state / "snapshots" / "Liked").glob("*.pins.json"))[-1]
    newest.write_text("{broken")
    (state / "local_additions.json").write_text("{broken")
    assert run("doctor", "--set-aside")[0] == 0
    assert [pin["file"] for pin in load_manifest(state)["Liked"]] == ["Alpha - One.mp3"]


def test_an_error_leads_there_and_a_dry_run_says_what_is_lost(run: Run, state: Path) -> None:
    (state / "local_additions.json").write_text("{broken")
    assert json.loads(run("--json", "like", "Delta - Four.mp3")[1])["error"]["action"] == "set_aside"
    [file] = json.loads(run("--json", "-n", "doctor", "--set-aside")[1])["data"]["damaged"]
    assert "last snapshot" in file["lost"] and file["path"].endswith("local_additions.json")


@pytest.mark.parametrize(("said", "gone"), [("n", False), ("y", True)])
def test_a_terminal_asks_and_says_what_is_lost(
    run: Run, state: Path, monkeypatch: pytest.MonkeyPatch, said: str, gone: bool
) -> None:
    (state / "favourites.json").write_text("{broken")
    asked: list[str] = []

    def answer(text: str) -> str:
        asked.append(text)
        return said

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", answer)
    run("doctor", "--set-aside")
    assert "No playlist is at the top then" in asked[0]
    assert bool(kept(state, "favourites.json")) == gone


def test_nothing_is_set_aside_without_the_disk(run: Run, state: Path) -> None:
    """The playlists are on it, so there would be no pins for them."""
    (state / "local_additions.json").write_text("{broken")
    (state.parent / "Playlists").rename(state.parent / "away")
    assert run("doctor", "--set-aside")[0] == 1
    assert kept(state, "local_additions.json") == []


def test_what_can_be_read_stays(run: Run, state: Path) -> None:
    before = {path: path.read_bytes() for path in state.glob("*.json")}
    assert run("doctor", "--set-aside")[0] == 0
    assert {path: path.read_bytes() for path in state.glob("*.json")} == before


@pytest.mark.parametrize("text", ["{broken", "7", '{"listenbrainz": 7}'])
def test_the_plays_that_were_sent_have_no_button(run: Run, state: Path, text: str) -> None:
    """Without the file all plays would be sent again."""
    (state / "scrobble_state.json").write_text(text)
    code, _, err = run("-n", "scrobble", "listenbrainz")
    assert code == 1 and "all of them are sent again" in err and "--set-aside" not in err
    assert run("doctor", "--set-aside")[0] == 0
    assert (state / "scrobble_state.json").read_text() == text

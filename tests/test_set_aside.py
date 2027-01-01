"""A damaged file with choices of the user: it stops what needs it, and only the user can go on without it."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from tarab.app import open_app
from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.manifest import load_manifest
from tarab.core.models import PlaylistEntry, TrackResult
from tarab.ops.edit import add_track
from tarab.services import daily_runs
from tests.test_sync_engine import FakeSource, files, remote
from tests.test_sync_engine import run as sync

LIKED = ["Alpha - One.mp3", "Beta - Two.mp3", "Gamma - Three.mp3"]

type Run = Callable[..., tuple[int, str, str]]

FILES = {
    "local_additions.json": "which songs you added",
    "favourites.json": "which playlists you keep at the top",
    "merged_files.json": "which songs were merged",
    "daily.json": "how the daily playlists were made",
    "dismissed.json": "which songs you do not want to be recommended",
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
    for name in LIKED:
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
    assert [pin["file"] for pin in load_manifest(state)["Liked"]] == [
        "Alpha - One.mp3",
        "Beta - Two.mp3",
        "Gamma - Three.mp3",
    ]


def test_a_damaged_snapshot_is_passed_over(run: Run, state: Path) -> None:
    newest = sorted((state / "snapshots" / "Liked").glob("*.pins.json"))[-1]
    newest.write_text("{broken")
    (state / "local_additions.json").write_text("{broken")
    assert run("doctor", "--set-aside")[0] == 0
    assert [pin["file"] for pin in load_manifest(state)["Liked"]] == [LIKED[0], LIKED[2], LIKED[1]]


@pytest.fixture
def synced(cfg: MusicConfig) -> FakeSource:
    """Mix has two songs of a service, and then two of the user."""
    source = FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Mix", 2)])
    sync(cfg, source)
    for song in ("Gamma - Three", "Delta - Four"):
        add(cfg, song)
    return source


def add(cfg: MusicConfig, song: str) -> None:
    """The user adds `song` to Mix, once more if it is there."""
    track = TrackResult(cfg.tracks_dir / f"{song}.mp3", song, 100)
    assert add_track(open_app(cfg).store, "Mix", track, on_duplicate="allow", position="end")[0] == "added"


def songs(cfg: MusicConfig) -> set[str]:
    return {path.name for path in cfg.tracks_dir.iterdir()}


def go_on_without(run: Run, cfg: MusicConfig, name: str) -> None:
    (cfg.state_dir / name).write_text("{broken")
    assert run("doctor", "--set-aside")[0] == 0


def test_a_sync_that_deletes_keeps_what_the_user_added(
    run: Run, cfg: MusicConfig, synced: FakeSource
) -> None:
    before, listed = songs(cfg), files(cfg, "Mix")
    go_on_without(run, cfg, "local_additions.json")
    sync(cfg, synced, prune_orphans=True)
    assert songs(cfg) == before and files(cfg, "Mix") == listed


def test_a_song_that_was_added_again_stays(run: Run, cfg: MusicConfig, synced: FakeSource) -> None:
    add(cfg, "Beta - Two")
    before = songs(cfg)
    go_on_without(run, cfg, "local_additions.json")
    synced.tracks = synced.tracks[:1]
    sync(cfg, synced, prune_orphans=True)
    assert songs(cfg) == before


@pytest.mark.parametrize("place", ["start", "2", "end"])
def test_a_song_whose_move_was_the_last_change_stays(run: Run, cfg: MusicConfig, place: str) -> None:
    """The snapshot of a move has the same songs, and not yet the pin."""
    titles = {"One": "Alpha", "Two": "Beta", "Three": "Gamma", "Four": "Delta"}
    source = FakeSource([remote(title, titles[title], "Mix", n) for n, title in enumerate(titles, start=1)])
    sync(cfg, source)
    moved = "Alpha - One" if place == "end" else "Gamma - Three"
    assert run("add", moved, "-p", "Mix", "--at", place, "--move")[0] == 0
    before = songs(cfg)
    go_on_without(run, cfg, "local_additions.json")
    source.tracks = [track for track in source.tracks if track.expected_stem != moved]
    sync(cfg, source, prune_orphans=True)
    assert songs(cfg) == before and f"{moved}.mp3" in files(cfg, "Mix")


def test_without_a_snapshot_every_song_stays(run: Run, cfg: MusicConfig, synced: FakeSource) -> None:
    before = songs(cfg)
    for pins in (cfg.state_dir / "snapshots" / "Mix").glob("*.pins.json"):
        pins.write_text("{broken")
    go_on_without(run, cfg, "local_additions.json")
    synced.tracks = synced.tracks[:1]
    sync(cfg, synced, prune_orphans=True)
    assert songs(cfg) == before and set(files(cfg, "Mix")) == before


@pytest.mark.parametrize("readable", [True, False])
def test_songs_of_a_playlist_that_a_sync_deleted_stay(
    run: Run, cfg: MusicConfig, synced: FakeSource, readable: bool
) -> None:
    synced.tracks = [remote("One", "Alpha", "Other", 1)]
    sync(cfg, synced, prune_orphans=True, remove_deleted_playlists=True)
    before = songs(cfg)
    assert files(cfg, "Mix") == [] and before == {"Alpha - One.mp3", "Gamma - Three.mp3", "Delta - Four.mp3"}
    for pins in (cfg.state_dir / "snapshots" / "Mix").glob("*.pins.json"):
        pins.write_text(pins.read_text() if readable else "{broken")
    go_on_without(run, cfg, "local_additions.json")
    sync(cfg, synced, prune_orphans=True, remove_deleted_playlists=True)
    assert songs(cfg) == before


def test_a_sync_that_deletes_keeps_the_songs_of_the_days(
    run: Run, cfg: MusicConfig, synced: FakeSource
) -> None:
    """One stayed when its day went, and one is of a day that is still there."""
    day, store = "Monday Recommendation", open_app(cfg).store
    for title in ("Tide", "Ember"):
        (cfg.tracks_dir / f"New - {title}.mp3").write_bytes(b"new")
    store.save(day, [PlaylistEntry(1, "New - Tide", store.entry_for_path(cfg.tracks_dir / "New - Tide.mp3"))])
    daily_runs.change(cfg.state_dir, lambda runs: runs.with_spared(["New - Ember.mp3"]))
    before = songs(cfg)
    sync(cfg, synced, prune_orphans=True)
    assert songs(cfg) == before
    go_on_without(run, cfg, "daily.json")
    sync(cfg, synced, prune_orphans=True)
    assert songs(cfg) == before
    store.delete(day)
    sync(cfg, synced, prune_orphans=True)
    assert songs(cfg) == before


def test_an_error_leads_there_and_a_dry_run_says_what_is_lost(run: Run, state: Path) -> None:
    (state / "local_additions.json").write_text("{broken")
    assert json.loads(run("--json", "like", "Delta - Four.mp3")[1])["error"]["action"] == "set_aside"
    [file] = json.loads(run("--json", "-n", "doctor", "--set-aside")[1])["data"]["damaged"]
    assert "until you unpin them" in file["lost"] and file["path"].endswith("local_additions.json")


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

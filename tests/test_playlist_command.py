"""`tarab playlist`: every place that stores a name, pins across syncs, empty playlists, undo."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from tarab.app import open_app
from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.favourites import load_favourites
from tarab.core.manifest import load_manifest, pin_track
from tarab.core.models import PlaylistEntry
from tarab.core.snapshots import Snapshots
from tarab.core.store import PlaylistStore
from tarab.health import CHECKS
from tarab.ops.move_into import move_into
from tarab.remotes import Base, load_base, save_base
from tarab.server import Service
from tarab.services.ytmusic import PushState
from tarab.sync.state import SyncedPlaylists
from tests.conftest import executable
from tests.fakes import FakeServer
from tests.test_regressions import cli, extend, make
from tests.test_server_sinks import ok
from tests.test_sync_engine import FakeSource, files, remote, run

A, B, C, D = "Alpha - One.mp3", "Beta - Two.mp3", "Gamma - Three.mp3", "Delta - Four.mp3"


def write(cfg: MusicConfig, name: str, *names: str) -> None:
    open_app(cfg).store.save(name, [PlaylistEntry(1, n[:-4], f"../Tracks/{n}") for n in names])


def call(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], *argv: str, code: int = 0) -> dict[str, Any]:
    capsys.readouterr()
    assert cli(cfg, "--json", *argv) == code
    envelope: dict[str, Any] = json.loads(capsys.readouterr().out)
    return envelope


def names(cfg: MusicConfig) -> list[str]:
    return open_app(cfg).store.names()


def tree(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.suffix != ".lock" and p.name != "activity.jsonl"
    }


@pytest.fixture
def players(sandbox: Path) -> MusicConfig:
    """A library with four file sinks."""
    return extend(
        sandbox,
        f'\n[sinks.folder]\nenabled = true\ndir = "{sandbox.as_posix()}/folder"\n'
        f'[sinks.device]\nenabled = true\ndir = "{sandbox.as_posix()}/device"\n'
        f'[sinks.cmus]\nenabled = true\ndir = "{sandbox.as_posix()}/cmus"\n',
    )


def copies(sandbox: Path, name: str) -> list[bool]:
    paths = (f"mpd/{name}.m3u", f"folder/{name}.xspf", f"device/{name}.m3u8", f"cmus/{name}")
    return [(sandbox / p).is_file() for p in paths]


def test_create_makes_an_empty_playlist_that_survives(
    players: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = players
    assert call(cfg, capsys, "playlist", "create", "New/Mix")["data"] == {"playlist": "New_Mix"}
    [new] = call(cfg, capsys, "list")["data"]
    assert (new["name"], new["tracks"], new["pinned"], new["duration"]) == ("New_Mix", 0, 0, 0)
    assert call(cfg, capsys, "list", "New_Mix")["data"] == []
    assert call(cfg, capsys, "list", "New_Mix", "--where", "artist:alpha")["data"] == []
    assert copies(sandbox, "New_Mix") == [True] * 4
    run(cfg, FakeSource([remote("One", "Alpha", "Other", 1)]), remove_deleted_playlists=True)
    app = open_app(cfg)
    assert app.store.names() == ["New_Mix", "Other"]
    assert not [f for n in ("playlist-entries", "playlist-links") for f in CHECKS.get(n).run(app)]
    assert call(cfg, capsys, "playlist", "create", "new_mix", code=2)["error"]["type"] == "UsageError"


def test_undo_tells_an_empty_playlist_from_a_missing_one(cfg: MusicConfig) -> None:
    """The file is there without even a header."""
    assert cli(cfg, "playlist", "create", "Mix") == 0
    make(cfg, "Mix", "Alpha - One")
    assert cli(cfg, "undo", "Mix") == 0
    assert names(cfg) == ["Mix"] and files(cfg, "Mix") == []
    (cfg.playlists_dir / "Blank.m3u8").write_text("")
    make(cfg, "Blank", "Alpha - One")
    assert cli(cfg, "undo", "Blank") == 0
    assert names(cfg) == ["Blank", "Mix"]


def test_undo_of_create_removes_it(cfg: MusicConfig) -> None:
    assert cli(cfg, "playlist", "create", "Mix") == 0
    assert cli(cfg, "undo") == 0
    assert names(cfg) == []


def test_create_never_empties_a_playlist_on_a_service(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("TARAB_SUBSONIC_PASSWORD", "pw")
    cfg = extend(sandbox, f'\n[sinks.subsonic]\nenabled = true\nurl = "{url}"\nuser = "me"\n')
    assert cli(cfg, "playlist", "create", "Jazz") == 0
    assert server.requests == []


@pytest.mark.parametrize("new", ["mix", "OTHER", "Mix", "...", "", "x" * 201, "Stray"])
def test_rename_refuses_unusable_names_and_changes_nothing(cfg: MusicConfig, new: str) -> None:
    write(cfg, "Mix", A)
    write(cfg, "Other", B)
    (cfg.playlists_dir / "Stray").mkdir()
    (cfg.playlists_dir / "Stray" / "mine.mp3").write_bytes(b"x")
    before = tree(cfg.tracks_dir.parent)
    old = "Other" if new == "mix" else "Mix"
    assert cli(cfg, "playlist", "rename", old, new) == 2
    assert tree(cfg.tracks_dir.parent) == before


def test_rename_can_change_only_the_case(cfg: MusicConfig) -> None:
    make(cfg, "mix", "Alpha - One", pin=True)
    assert cli(cfg, "playlist", "rename", "MIX", "Mix") == 0
    assert names(cfg) == ["Mix"] and list(load_manifest(cfg.state_dir)) == ["Mix"]
    assert sorted(os.listdir(cfg.playlists_dir)) == ["Mix", "Mix.m3u8"]


def test_wrong_arguments_are_refused(cfg: MusicConfig) -> None:
    write(cfg, "Mix", A, B)
    before = tree(cfg.playlists_dir)
    for argv in (
        ["create", "A", "B"],
        ["rename", "Mix"],
        ["move", "Mix", "1"],
        ["move", "Mix", "--to", "1"],
        ["move", "Mix", "1", "--to", "middle"],
        ["move", "Mix", "1", "3", "--to", "2"],
        ["move", "Mix", "--into", "New"],
        ["move", "Mix", "1", "3", "--into", "New"],
        ["move", "Mix", "1", "--into", "mix"],
        ["move", "Mix", "1", "--into", "..."],
        ["move", "Mix", "1", "--into", "Monday Recommendation"],
        ["move", "Mix", "1", "--to", "1", "--into", "New"],
        ["move", "Mix", "1", "--to", "1", "--at", "1"],
        ["drop", "Mix", "1", "--at", "1"],
        ["drop", "Mix", "1", "--into", "New"],
        ["create", "New", "--to", "1", "--into", "Mix"],
        ["drop", "Mix"],
        ["drop", "Mix", "1", "0"],
        ["drop", "Mix", "1", "-1"],
        ["drop", "Mix", "one"],
        ["drop", "Mix", "1", "--to", "2"],
        ["drop", "Nope", "1"],
        ["delete", "Mix", "Nope"],
    ):
        assert cli(cfg, "playlist", *argv) == 2, argv
    assert tree(cfg.playlists_dir) == before


def test_rename_moves_everything_stored_under_the_name(
    players: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only what `undo` needs is left."""
    cfg = players
    make(cfg, "Old", "Alpha - One", "Beta - Two", pin=True)
    save_base(cfg.state_dir, "subsonic", "Old", Base("p1", {A: "s1"}, 0))
    push = PushState(cfg.state_dir)
    push.playlists["Old"] = "PL1"
    push.save()
    pins = load_manifest(cfg.state_dir)["Old"]
    envelope = call(cfg, capsys, "playlist", "rename", "old", "New")
    assert envelope["data"] == {"playlist": "New", "from": "Old"}
    assert any("keeps its title on subsonic, ytmusic" in w for w in envelope["meta"]["warnings"])
    assert files(cfg, "New") == [A, B] and sorted(os.listdir(cfg.playlists_dir / "New")) == [A, B]
    assert load_manifest(cfg.state_dir) == {"New": pins}
    assert load_base(cfg.state_dir, "subsonic", "New").id == "p1"
    assert PushState(cfg.state_dir).playlists == {"New": "PL1"}
    assert copies(sandbox, "New") == [True] * 4 and copies(sandbox, "Old") == [False] * 4
    assert sorted(os.listdir(sandbox / "device" / "Tracks")) == [A, B]
    left = [p for p in sandbox.rglob("*") if "Old" in p.name]
    left += [p for p in sandbox.rglob("*") if p.is_file() and b"Old" in p.read_bytes()]
    left.remove(cfg.state_dir / "activity.jsonl")
    assert [p.name.split(".", 1)[1] for p in left] == ["renamed.json"]


def test_undo_and_redo_of_a_rename(cfg: MusicConfig) -> None:
    make(cfg, "Old", "Alpha - One", pin=True)
    pins = load_manifest(cfg.state_dir)["Old"]
    assert cli(cfg, "playlist", "rename", "Old", "New") == 0
    assert cli(cfg, "-n", "undo") == 0
    assert names(cfg) == ["New"]
    for expected in ("Old", "New", "Old"):
        assert cli(cfg, "undo") == 0
        assert names(cfg) == [expected] and load_manifest(cfg.state_dir) == {expected: pins}


def test_undo_history_of_a_deleted_playlist_survives_a_rename_to_its_name(cfg: MusicConfig) -> None:
    write(cfg, "New", A)
    write(cfg, "Old", B)
    assert cli(cfg, "playlist", "delete", "New") == 0
    assert cli(cfg, "playlist", "rename", "Old", "New") == 0
    assert cli(cfg, "undo", "New") == 0
    assert names(cfg) == ["Old"]
    assert cli(cfg, "undo", "New") == 0
    assert files(cfg, "New") == [A] and files(cfg, "Old") == [B]


def test_renamed_synced_playlist_is_kept_and_the_old_one_returns(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """The links are made again, and the pin is kept."""
    source = FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Other", 1)])
    run(cfg, source)
    make(cfg, "Mix", "Gamma - Three", pin=True)
    envelope = call(cfg, capsys, "playlist", "rename", "Mix", "Mine")
    assert any("the next sync creates it again" in w for w in envelope["meta"]["warnings"])
    assert SyncedPlaylists(cfg.state_dir).get("fake") == ["Other"]
    run(cfg, source, remove_deleted_playlists=True)
    assert files(cfg, "Mine") == [A, C] and files(cfg, "Mix") == [A]
    renamed_there = FakeSource([remote("Two", "Beta", "Mine", 1)])
    run(cfg, renamed_there, remove_deleted_playlists=True)
    assert files(cfg, "Mine") == [B, C]


def test_config_that_names_the_playlist_is_reported(
    sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = extend(
        sandbox,
        f'\n[sinks.device]\nenabled = true\ndir = "{sandbox.as_posix()}/device"\nplaylists = ["Mix"]\n'
        '[smart."Best"]\nsource = "mix"\n[smart."Auto"]\nwhere = "playlist:mix"\n',
    )
    write(cfg, "Mix", A)
    write(cfg, "Auto", B)
    config = (sandbox / "config.toml").read_text()
    warning = call(cfg, capsys, "playlist", "rename", "Mix", "New")["meta"]["warnings"][0]
    for key in ("[sinks.device] playlists", '[smart."Best"] source', '[smart."Auto"] where'):
        assert key in warning
    assert "comes back" in call(cfg, capsys, "playlist", "delete", "auto")["meta"]["warnings"][0]
    assert "smart playlist" in call(cfg, capsys, "playlist", "create", "Auto")["meta"]["warnings"][0]
    assert (sandbox / "config.toml").read_text() == config


def test_delete_and_undo_bring_back_tracks_pins_and_players(
    players: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = players
    make(cfg, "Mix", "Alpha - One", "Beta - Two", pin=True)
    write(cfg, "Keep", C)
    pins = load_manifest(cfg.state_dir)
    assert call(cfg, capsys, "playlist", "delete", "mix", "Mix")["data"] == {"deleted": ["Mix"]}
    assert names(cfg) == ["Keep"] and load_manifest(cfg.state_dir) == {}
    assert copies(sandbox, "Mix") == [False] * 4 and not (cfg.playlists_dir / "Mix").exists()
    assert cli(cfg, "undo", "Mix") == 0
    assert files(cfg, "Mix") == [A, B] and load_manifest(cfg.state_dir) == pins
    assert copies(sandbox, "Mix") == [True] * 4


def test_delete_keeps_the_copy_on_a_service_and_says_so(
    sandbox: Path,
    fake: tuple[FakeServer, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    server, url = fake
    monkeypatch.setenv("TARAB_SUBSONIC_PASSWORD", "pw")
    cfg = extend(sandbox, f'\n[sinks.subsonic]\nenabled = true\nurl = "{url}"\nuser = "me"\n')
    server.routes[("GET", "/rest/getPlaylists")] = ok(playlists={"playlist": [{"id": "p", "name": "Mix"}]})
    write(cfg, "Mix", A)
    save_base(cfg.state_dir, "subsonic", "Mix", Base("p", {A: "s1"}, 0))
    warnings = call(cfg, capsys, "playlist", "delete", "Mix")["meta"]["warnings"]
    assert warnings == ["'Mix' was deleted here only; delete it yourself on subsonic."]
    assert server.requests == []


def test_a_new_playlist_is_not_removed_because_a_deleted_one_was_synced(cfg: MusicConfig) -> None:
    run(cfg, FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Other", 1)]))
    assert cli(cfg, "playlist", "delete", "Mix") == 0
    write(cfg, "Mix", C)
    run(cfg, FakeSource([remote("Two", "Beta", "Other", 1)]), remove_deleted_playlists=True)
    assert files(cfg, "Mix") == [C]


@pytest.mark.parametrize(
    ("stderr", "warned"), [("remove X.toml: no such file or directory", 0), ("locked", 1)]
)
def test_cliamp_may_not_have_the_deleted_playlist(
    cfg: MusicConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stderr: str,
    warned: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "bin").mkdir()
    cliamp = tmp_path / "bin" / "cliamp"
    cliamp.write_text(f"#!/bin/sh\necho '{stderr}' >&2\nexit 1\n")
    executable(cliamp)
    write(cfg, "Mix", A)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert len(call(cfg, capsys, "playlist", "delete", "Mix")["meta"]["warnings"]) == warned


@pytest.mark.parametrize(
    ("positions", "to", "expected"),
    [
        (["1"], "3", [B, A, A, C]),
        (["3"], "start", [A, A, B, C]),
        (["4", "2"], "1", [B, C, A, A]),
        (["1", "2"], "end", [A, C, A, B]),
        (["1"], "-2", [B, A, A, C]),
        (["2", "2"], "99", [A, A, C, B]),
    ],
)
def test_move(
    cfg: MusicConfig,
    positions: list[str],
    to: str,
    expected: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    write(cfg, "Mix", A, B, A, C)
    taken = len(Snapshots(cfg.state_dir).list("Mix"))
    data = call(cfg, capsys, "playlist", "move", "mix", *positions, "--to", to)["data"]
    assert files(cfg, "Mix") == expected
    assert data["playlist"] == "Mix" and len(data["moved"]) == len(set(positions))
    assert len(Snapshots(cfg.state_dir).list("Mix")) == taken + 1
    assert cli(cfg, "undo") == 0
    assert files(cfg, "Mix") == [A, B, A, C]


@pytest.mark.parametrize(
    ("position", "to"), [(p, t) for p in ("1", "2", "3", "4") for t in ("start", "2", "3", "-1", "end")]
)
@pytest.mark.parametrize("recorded", [("start", "end"), (1, 4), ("1", "-2"), (2, 3)])
def test_moved_pins_stay_where_they_were_put(
    cfg: MusicConfig, position: str, to: str, recorded: tuple[str | int, str | int]
) -> None:
    """The songs of the service follow the service."""
    source = FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Mix", 2)])
    for name, at in zip((C, D), recorded, strict=True):
        pin_track(cfg.state_dir, "Mix", name, name[:-4], 1, position=at)
    run(cfg, source)
    before = files(cfg, "Mix")
    if before[int(position) - 1] in (A, B):
        return
    assert cli(cfg, "playlist", "move", "Mix", position, "--to", to) == 0
    moved = files(cfg, "Mix")
    run(cfg, source)
    assert files(cfg, "Mix") == moved
    assert cli(cfg, "undo", "Mix") == 0
    if moved != before:
        run(cfg, source)
        assert files(cfg, "Mix") == before


def test_moving_several_pins_to_the_start_keeps_their_order_after_a_sync(cfg: MusicConfig) -> None:
    source = FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Mix", 2)])
    run(cfg, source)
    make(cfg, "Mix", "Gamma - Three", "Delta - Four", pin=True)
    assert cli(cfg, "playlist", "move", "Mix", "3", "4", "--to", "start") == 0
    run(cfg, source)
    assert files(cfg, "Mix") == [C, D, A, B]


def test_moving_a_track_of_the_service_warns(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    run(cfg, FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Mix", 2)]))
    make(cfg, "Mix", "Gamma - Three", pin=True)
    assert not call(cfg, capsys, "playlist", "move", "Mix", "3", "--to", "1")["meta"]["warnings"]
    assert call(cfg, capsys, "playlist", "move", "Mix", "3", "--to", "1")["meta"]["warnings"]
    assert call(cfg, capsys, "playlist", "drop", "Mix", "1")["meta"]["warnings"]


def test_drop_removes_one_of_several_copies_and_unpins_with_the_last(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    write(cfg, "Mix", A, B, A, C)
    pin_track(cfg.state_dir, "Mix", A, "Alpha - One", 1, position="end")
    pin_track(cfg.state_dir, "Mix", C, "Gamma - Three", 1, position="end")
    assert call(cfg, capsys, "playlist", "drop", "Mix", "3")["data"] == {"playlist": "Mix", "removed": [A]}
    assert files(cfg, "Mix") == [A, B, C]
    assert {p["file"] for p in load_manifest(cfg.state_dir)["Mix"]} == {A, C}
    assert (cfg.playlists_dir / "Mix" / A).is_file()
    assert cli(cfg, "playlist", "drop", "Mix", "1", "2", "3") == 0
    assert names(cfg) == ["Mix"] and files(cfg, "Mix") == [] and load_manifest(cfg.state_dir) == {}
    assert cli(cfg, "undo") == 0
    assert files(cfg, "Mix") == [A, B, C] and len(load_manifest(cfg.state_dir)["Mix"]) == 2


def test_dropping_a_pin_does_not_shift_the_others(cfg: MusicConfig) -> None:
    source = FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Mix", 2)])
    pin_track(cfg.state_dir, "Mix", C, "Gamma - Three", 1, position=1)
    pin_track(cfg.state_dir, "Mix", D, "Delta - Four", 1, position=2)
    run(cfg, source)
    assert files(cfg, "Mix") == [C, D, A, B]
    assert cli(cfg, "playlist", "drop", "Mix", "1") == 0
    run(cfg, source)
    assert files(cfg, "Mix") == [D, A, B]


def test_list_numbers_tracks_by_their_position(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    write(cfg, "Mix", A, B, A, C)
    rows = call(cfg, capsys, "list", "Mix")["data"]
    assert [(r["index"], r["file"]) for r in rows] == [(1, A), (2, B), (3, A), (4, C)]
    rows = call(cfg, capsys, "list", "Mix", "--where", "NOT artist:beta")["data"]
    assert [(r["index"], r["file"]) for r in rows] == [(1, A), (3, A), (4, C)]


@pytest.mark.parametrize(("typed", "saved"), [("a/b", "a_b"), ("mix (PART)", "Mix (part)"), ("New", "New")])
def test_a_part_is_told_by_the_name_it_was_saved_under(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], typed: str, saved: str
) -> None:
    """The GUI opens the playlist that the answer names."""
    write(cfg, "Mix", A, B)
    write(cfg, "Mix (part)", A)
    assert call(cfg, capsys, "slice", "Mix", "--into", typed)["data"]["playlist"] == saved
    assert files(cfg, saved) == [A, B] and set(names(cfg)) == {"Mix", "Mix (part)", saved}


def test_dry_run_changes_nothing(players: MusicConfig, sandbox: Path) -> None:
    make(players, "Mix", "Alpha - One", "Beta - Two", pin=True)
    before = tree(sandbox)
    for argv in (
        ["create", "New"],
        ["rename", "Mix", "New"],
        ["delete", "Mix"],
        ["move", "Mix", "1", "--to", "end"],
        ["move", "Mix", "1", "--into", "New"],
        ["drop", "Mix", "1"],
    ):
        assert cli(players, "playlist", *argv, "--dry-run") == 0
    assert tree(sandbox) == before


def test_available_through_serve(cfg: MusicConfig) -> None:
    write(cfg, "Mix", A, B)
    service = Service(cfg.tracks_dir.parent / "config.toml")
    for args, data in (
        (["create", "New"], {"playlist": "New"}),
        (["move", "Mix", "2", "--to", "1"], {"playlist": "Mix", "moved": [B]}),
        (["rename", "Mix", "Other"], {"playlist": "Other", "from": "Mix"}),
        (["delete", "New"], {"deleted": ["New"]}),
    ):
        envelope = service.command(["playlist", *args])
        assert envelope["ok"] and envelope["data"] == data
    assert service.command(["undo"])["data"]["playlist"] == "New"


def test_completion_offers_playlists(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["completion", "bash"]) == 0
    script = capsys.readouterr().out
    assert (
        "_shtab_tarab_playlist_pos_0_choices=(create rename delete move drop sort pin unpin cover)" in script
    )
    assert "_shtab_tarab_playlist_pos_1_COMPGEN=_tarab_playlists" in script


def favourites(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> list[str]:
    return [p["name"] for p in call(cfg, capsys, "list")["data"] if p["favourite"]]


def test_pinned_playlists_are_told_and_nothing_else_changes(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("Focus", "Gym", "Mix"):
        write(cfg, name, A)
    before = tree(cfg.playlists_dir)
    assert favourites(cfg, capsys) == []
    assert call(cfg, capsys, "playlist", "pin", "mix", "Gym", "Mix")["data"] == {"playlists": ["Mix", "Gym"]}
    assert favourites(cfg, capsys) == ["Gym", "Mix"]
    assert cli(cfg, "list") == 0
    assert "Gym: 1 song, 1 s, at the top" in capsys.readouterr().out
    assert call(cfg, capsys, "playlist", "unpin", "Gym")["data"] == {"playlists": ["Gym"]}
    assert favourites(cfg, capsys) == ["Mix"] and tree(cfg.playlists_dir) == before
    assert cli(cfg, "playlist", "pin", "Focus", "Nope") != 0
    assert cli(cfg, "playlist", "pin", "Focus", "--dry-run") == 0
    assert favourites(cfg, capsys) == ["Mix"]


def test_a_pin_follows_a_rename_and_goes_with_its_playlist(cfg: MusicConfig) -> None:
    """The file goes behind the back of Tarab."""
    write(cfg, "Mix", A)
    assert cli(cfg, "playlist", "pin", "Mix") == 0
    assert cli(cfg, "playlist", "rename", "Mix", "Gym") == 0
    assert load_favourites(cfg.state_dir) == {"Gym"}
    assert cli(cfg, "undo") == 0
    assert load_favourites(cfg.state_dir) == {"Mix"}
    assert cli(cfg, "playlist", "delete", "Mix") == 0
    assert load_favourites(cfg.state_dir) == set()
    write(cfg, "Mix", A)
    assert cli(cfg, "playlist", "pin", "Mix") == 0
    (cfg.playlists_dir / "Mix.m3u8").unlink()
    shutil.rmtree(cfg.playlists_dir / "Mix")
    assert cli(cfg, "playlist", "create", "Mix") == 0
    assert load_favourites(cfg.state_dir) == set()


@pytest.mark.parametrize("text", ["{", "{}", "[1]"])
def test_a_damaged_list_of_pins_is_not_overwritten(cfg: MusicConfig, text: str) -> None:
    write(cfg, "Mix", A)
    path = cfg.state_dir / "favourites.json"
    path.write_text(text)
    for args in (("pin", "Mix"), ("rename", "Mix", "Gym"), ("delete", "Mix")):
        assert cli(cfg, "playlist", *args) != 0
    assert path.read_text() == text and names(cfg) == ["Mix"]


def test_undo_takes_back_the_last_change_of_several_playlists(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    write(cfg, "Mix", A, B)
    write(cfg, "Gym", C)
    pin_track(cfg.state_dir, "Gym", C, "Gamma - Three", 1, position="end")
    assert cli(cfg, "playlist", "delete", "Mix", "Gym") == 0
    assert cli(cfg, "-n", "undo", "Mix", "Gym") == 0 and names(cfg) == []
    undone = call(cfg, capsys, "undo", "--", "Mix", "Gym", "Mix")["data"]["undone"]
    assert [(it["playlist"], it["tracks"]) for it in undone] == [("Mix", 2), ("Gym", 1)]
    assert files(cfg, "Mix") == [A, B] and files(cfg, "Gym") == [C]
    assert [pin["file"] for pin in load_manifest(cfg.state_dir)["Gym"]] == [C]
    assert cli(cfg, "undo", "Mix", "Gym") == 0
    assert names(cfg) == [], "again, it is done again"


def test_undo_restores_none_when_one_cannot_be(cfg: MusicConfig) -> None:
    write(cfg, "Mix", A)
    write(cfg, "Old", B)
    write(cfg, "Mix", A, B)
    assert cli(cfg, "playlist", "rename", "Old", "New") == 0
    write(cfg, "Old", C)
    before = tree(cfg.tracks_dir.parent)
    for wanted in (["Mix", "Nope"], ["Mix", "New"]):
        assert cli(cfg, "undo", *wanted) == 2
        assert tree(cfg.tracks_dir.parent) == before


def test_undo_gives_one_name_to_one_playlist_only(cfg: MusicConfig) -> None:
    write(cfg, "Old", A)
    assert cli(cfg, "playlist", "rename", "Old", "First") == 0
    write(cfg, "Old", B)
    assert cli(cfg, "playlist", "rename", "Old", "Second") == 0
    before = tree(cfg.tracks_dir.parent)
    assert cli(cfg, "undo", "First", "Second") == 2
    assert tree(cfg.tracks_dir.parent) == before


def test_earlier_versions_are_those_of_one_playlist(cfg: MusicConfig) -> None:
    write(cfg, "Mix", A)
    write(cfg, "Gym", B)
    assert cli(cfg, "undo", "Mix", "Gym", "--list") == 2
    assert cli(cfg, "undo", "Mix", "Gym", "--to", "x") == 2


def test_move_into_another_playlist(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    """Of a song that is there twice only the chosen entry goes; the pin goes with the last one."""
    write(cfg, "Mix", A, B, A, C)
    write(cfg, "Gym", D)
    for file in (A, C):
        pin_track(cfg.state_dir, "Mix", file, file[:-4], 1, position="end")
    data = call(cfg, capsys, "playlist", "move", "--into=gym", "--", "mix", "4", "1")["data"]
    assert data == {"playlist": "Mix", "into": "Gym", "moved": [A, C], "changed": ["Mix", "Gym"]}
    assert files(cfg, "Mix") == [B, A] and files(cfg, "Gym") == [A, C, D]
    pinned = {name: [pin["file"] for pin in pins] for name, pins in load_manifest(cfg.state_dir).items()}
    assert pinned == {"Mix": [A], "Gym": [C, A]}
    assert cli(cfg, "undo", "--", *data["changed"]) == 0
    assert files(cfg, "Mix") == [A, B, A, C] and files(cfg, "Gym") == [D]
    assert {name: len(pins) for name, pins in load_manifest(cfg.state_dir).items()} == {"Mix": 2}
    assert cli(cfg, "undo", "--", *data["changed"]) == 0
    assert files(cfg, "Mix") == [B, A] and files(cfg, "Gym") == [A, C, D]


@pytest.mark.parametrize(
    ("place", "expected"), [("start", [A, C, B, D]), ("end", [B, D, A, C]), ("2", [B, A, C, D])]
)
def test_move_to_a_place_in_another_playlist(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], place: str, expected: list[str]
) -> None:
    """They stay together, and one undo takes both back."""
    write(cfg, "Mix", A, C)
    write(cfg, "Gym", B, D)
    data = call(cfg, capsys, "playlist", "move", "--into=Gym", f"--at={place}", "--", "Mix", "1", "2")["data"]
    assert files(cfg, "Gym") == expected and files(cfg, "Mix") == []
    assert cli(cfg, "undo", "--", *data["changed"]) == 0
    assert files(cfg, "Gym") == [B, D] and files(cfg, "Mix") == [A, C]


def test_what_the_other_playlist_has_only_leaves_this_one(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """Undoing the other one too would take back an older change of it."""
    write(cfg, "Mix", A, B, A)
    write(cfg, "Gym", A)
    data = call(cfg, capsys, "playlist", "move", "--into=Gym", "--", "Mix", "1", "3")["data"]
    assert (data["moved"], data["changed"]) == ([A, A], ["Mix"])
    assert files(cfg, "Mix") == [B] and files(cfg, "Gym") == [A]
    assert len(Snapshots(cfg.state_dir).list("Gym")) == 1


def test_move_into_a_new_playlist_and_back(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    write(cfg, "Mix", A, B, A)
    data = call(cfg, capsys, "playlist", "move", "--into=New", "--", "Mix", "1", "3")["data"]
    assert files(cfg, "New") == [A] and files(cfg, "Mix") == [B]
    assert cli(cfg, "undo", *data["changed"]) == 0
    assert names(cfg) == ["Mix"] and files(cfg, "Mix") == [A, B, A]


def test_a_smart_playlist_takes_no_songs(
    cfg: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(cfg, "Mix", A)
    cfg = extend(sandbox, '\n[smart."Loud"]\nartist = ["Alpha"]\n')
    before = tree(cfg.playlists_dir)
    error = call(cfg, capsys, "playlist", "move", "--into=loud", "--", "Mix", "1", code=2)["error"]
    assert "smart playlist" in error["message"]
    assert tree(cfg.playlists_dir) == before


@pytest.mark.parametrize(
    ("name", "why"), [("Loud", "smart playlist"), ("Monday Recommendation", "every week")]
)
def test_songs_are_not_ordered_where_tarab_orders_them(
    cfg: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str], name: str, why: str
) -> None:
    """A rename makes the one of a day the user's."""
    write(cfg, name, A, B)
    cfg = extend(sandbox, '\n[smart."Loud"]\nartist = ["Alpha"]\n')
    error = call(cfg, capsys, "playlist", "move", "--to=end", "--", name.lower(), "1", code=2)["error"]
    assert why in error["message"] and files(cfg, name) == [A, B]
    if name != "Loud":
        assert cli(cfg, "playlist", "rename", name, "Kept") == 0
        assert cli(cfg, "playlist", "move", "--to=end", "--", "Kept", "1") == 0
        assert files(cfg, "Kept") == [B, A]


def test_a_crash_between_the_two_playlists_loses_no_song(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(cfg, "Mix", A, B)
    save = PlaylistStore.save

    def crash(store: PlaylistStore, name: str, *args: Any, **options: Any) -> Any:
        if name == "Mix":
            raise KeyboardInterrupt
        return save(store, name, *args, **options)

    with monkeypatch.context() as broken:
        broken.setattr(PlaylistStore, "save", crash)
        with pytest.raises(KeyboardInterrupt):
            move_into(open_app(cfg).store, "Mix", [1], "Gym")
    assert files(cfg, "Mix") == [A, B] and files(cfg, "Gym") == [A]
    assert cli(cfg, "playlist", "move", "--into=Gym", "--", "Mix", "1") == 0
    assert files(cfg, "Mix") == [B] and files(cfg, "Gym") == [A]

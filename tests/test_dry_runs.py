"""What a dry run tells, and that it leaves everything as it was: sync, pull, push, repairs and merges."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.manifest import pin_track
from musicctl.sources import SOURCES
from musicctl.sync.state import SyncedPlaylists
from tests.test_audio_duplicates import KEPT, OLD, lib, save  # noqa: F401  # a fixture
from tests.test_remote_pull import NAMES, YTMusic, ids, mix, push
from tests.test_sync_engine import FakeSource, remote

CACHES = ("tags_cache.", "search.db", "video_addresses", "ytm_searches")  # with the lock of the first
"""What musicctl reads faster next time. All else in the folders of the user must stay as it is."""


def tree(root: Path) -> dict[str, tuple[int, bytes]]:
    """Every file, also locks and logs, except `CACHES`."""
    return {
        str(path.relative_to(root)): (path.stat().st_ino, path.read_bytes())
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.name.startswith(CACHES) and "bin/" not in str(path)
    }


def preview(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], *args: str) -> list[dict[str, Any]]:
    """What `args` would change; nothing on the disk may."""
    root = cfg.tracks_dir.parent
    before = tree(root)
    capsys.readouterr()
    main(["-c", str(cfg.path), "--json", "--dry-run", *args])
    answer = json.loads(capsys.readouterr().out)
    assert tree(root) == before
    assert answer["meta"]["dry_run"], answer
    found: list[dict[str, Any]] = answer["meta"]["would"]
    return found


def source(monkeypatch: pytest.MonkeyPatch, *tracks: Any) -> FakeSource:
    fake = FakeSource(list(tracks))
    monkeypatch.setitem(SOURCES._items, "spotify", fake)
    fake.name = "spotify"
    return fake


def test_a_sync(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    save(cfg, "Mix", "Alpha - One.mp3", "Gamma - Three.mp3")
    save(cfg, "Gone", "Delta - Four.mp3")
    SyncedPlaylists(cfg.state_dir).set("spotify", ["Mix", "Gone"])
    assert cfg.path
    cfg.path.write_text(
        cfg.path.read_text().replace(
            "[sync]", "[sync]\nremove_deleted_playlists = true\nprune_orphans = true"
        )
    )
    fake = source(
        monkeypatch,
        remote("One", "Alpha", "Mix", 1),
        remote("New", "Zeta", "Mix", 2),
        remote("Two", "Beta", "Other", 1),
    )
    found = preview(cfg, capsys, "sync", "spotify")
    assert [(it["what"], it["items"], it["deletes"]) for it in found] == [
        ("download 1 song", ["Zeta - New"], False),
        ("add 1 song to Mix", ["Zeta - New"], False),
        ("remove 1 song from Mix", ["Gamma - Three"], True),
        ("create the playlist Other with 1 song", [], False),
        ("delete the playlist Gone, as on the service", [], True),
        # Gamma leaves its last playlist only with this very sync, and so does Delta.
        ("delete 2 songs that no playlist uses, for good", ["Delta - Four.mp3", "Gamma - Three.mp3"], True),
    ]
    assert fake.downloaded == []
    # And that is what the sync does.
    assert main(["-c", str(cfg.path), "-q", "sync", "spotify", "--no-refresh"]) == 0
    assert sorted(p.name for p in cfg.tracks_dir.iterdir()) == [
        "Alpha - One.mp3",
        "Beta - Two.mp3",
        "Zeta - New.mp3",
    ]
    assert preview(cfg, capsys, "sync", "spotify") == []


def test_a_sync_that_changes_only_the_order(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    save(cfg, "Mix", "Alpha - One.mp3", "Beta - Two.mp3")
    source(monkeypatch, remote("One", "Alpha", "Mix", 2), remote("Two", "Beta", "Mix", 1))
    assert [it["what"] for it in preview(cfg, capsys, "sync", "spotify")] == ["change the order of Mix"]


def test_a_repair(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    pin_track(cfg.state_dir, "Mix", "Gone.mp3", "Gone", 1)
    [found] = preview(cfg, capsys, "doctor", "--fix", "--only", "pins")
    assert found["what"] == "fix 1 problem" and "Gone" in found["items"][0]


def test_a_merge(lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    save(lib, "Mix", OLD)
    moved, used = preview(lib, capsys, "duplicates", "--merge")
    assert (moved["what"], moved["items"]) == (
        "move 1 file to the trash folder",
        [f"{OLD} (stays: {KEPT})"],
    )
    assert moved["deletes"] and used["items"] == ["Mix"]


@pytest.fixture
def ytmusic(tmp_path: Path, sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> YTMusic:
    return YTMusic(tmp_path, monkeypatch)


def test_a_push_and_a_pull(cfg: MusicConfig, ytmusic: YTMusic, capsys: pytest.CaptureFixture[str]) -> None:
    save(cfg, "Mix", *(f"{name}.mp3" for name in NAMES[:2]))
    [new] = preview(cfg, capsys, "push", "ytmusic", "Mix", "--privacy", "UNLISTED")
    assert new["what"] == "create the unlisted playlist Mix with 2 songs" and not ytmusic.exists
    assert push(cfg, ytmusic)
    assert preview(cfg, capsys, "push", "ytmusic", "Mix") == []
    save(cfg, "Mix", "Alpha - One.mp3", "Gamma - Three.mp3")
    ytmusic.tracks = there = ids(ytmusic, "Beta - Two", "Delta - Four")
    found = preview(cfg, capsys, "push", "ytmusic", "Mix")
    assert [(it["what"], it["items"], it["deletes"]) for it in found] == [
        ("add 2 songs to Mix there", ["Alpha - One", "Gamma - Three"], False),
        ("remove 1 song from Mix there, as here", ["Beta - Two"], True),
        ("remove 1 song that only Mix there has", ["Delta - Four"], True),
    ]
    assert ytmusic.tracks == there
    added = {"what": "add 1 song to Mix", "items": ["Delta - Four"], "deletes": False}
    assert preview(cfg, capsys, "pull", "ytmusic", "Mix") == [added]
    removed = {"what": "remove 1 song from Mix", "items": ["Alpha - One"], "deletes": True}
    assert preview(cfg, capsys, "pull", "ytmusic", "Mix", "--remove") == [added, removed]
    assert mix(cfg) == ["Alpha - One", "Gamma - Three"]


def test_people_read_the_same(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    pin_track(cfg.state_dir, "Mix", "Gone.mp3", "Gone", 1)
    command = ("-c", str(cfg.path), "-n", "doctor", "--fix", "--only", "pins")
    main([*command])
    assert capsys.readouterr().out.startswith("Would fix 1 problem\n    ")
    main(["-c", str(cfg.path), "-q", "doctor", "--fix", "--only", "pins"])
    capsys.readouterr()
    main([*command])
    assert capsys.readouterr().out == "Nothing would change.\n"
    assert load_config(cfg.path) is not None

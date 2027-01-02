"""Earlier versions of a playlist: the list, going back, and taking that back."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.manifest import load_manifest, pin_track
from tarab.core.snapshots import Snapshots
from tests.test_audio_duplicates import save
from tests.test_remote_pull import mix

A, B, C = "Alpha - One.mp3", "Beta - Two.mp3", "Gamma - Three.mp3"


def cli(cfg: MusicConfig, *args: str) -> int:
    return main(["-c", str(cfg.path), *args])


def versions(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], name: str = "Mix") -> list[dict[str, Any]]:
    capsys.readouterr()
    assert cli(cfg, "--json", "undo", name, "--list") == 0
    found: list[dict[str, Any]] = json.loads(capsys.readouterr().out)["data"]["versions"]
    return found


def test_what_each_version_was_and_what_ended_it(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """There is none for the time before there was a playlist."""
    for files in ([A], [A, B, C], [C, B], [B, C]):
        save(cfg, "Mix", *files)
    assert cli(cfg, "-q", "playlist", "rename", "Mix", "New") == 0
    found = versions(cfg, capsys, "New")
    assert [(it["tracks"], it["change"]) for it in found] == [
        (2, "renamed, was Mix"),
        (2, "order changed"),
        (3, "1 song removed"),
        (1, "2 songs added"),
    ]
    assert found[0]["until"] > found[-1]["until"]
    assert cli(cfg, "undo", "New", "--list") == 0
    assert "4 earlier versions" in capsys.readouterr().out


def test_going_back_can_be_undone(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    """The oldest can be chosen again."""
    pin_track(cfg.state_dir, "Mix", A, "One", 1, position="end")
    save(cfg, "Mix", A)
    save(cfg, "Mix", A, B)
    save(cfg, "Mix", C)
    oldest = versions(cfg, capsys)[-1]
    assert cli(cfg, "-q", "-n", "undo", "Mix", "--to", oldest["id"]) == 0
    assert mix(cfg) == ["Gamma - Three"]
    (cfg.state_dir / "manifest.json").unlink(missing_ok=True)
    assert cli(cfg, "-q", "undo", "Mix", "--to", oldest["id"]) == 0
    assert mix(cfg) == ["Alpha - One"]
    assert [pin["file"] for pin in load_manifest(cfg.state_dir)["Mix"]] == [A]
    assert oldest in versions(cfg, capsys)
    assert cli(cfg, "-q", "undo", "Mix") == 0
    assert mix(cfg) == ["Gamma - Three"]


def test_versions_that_do_not_exist(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    save(cfg, "Mix", A)
    [before] = Snapshots(cfg.state_dir).list("Mix")
    assert versions(cfg, capsys) == []
    for wrong in ("20200101T000000000000Z", "../Mix", "", before.stem):
        assert cli(cfg, "undo", "Mix", "--to", wrong) == 2
    assert "has no version" in capsys.readouterr().err
    assert cli(cfg, "undo", "--to", "x") == 2 and cli(cfg, "undo", "Mix", "--list", "--to", "x") == 2
    assert mix(cfg) == ["Alpha - One"]


def test_undo_again_and_again_keeps_the_earlier_versions(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    for files in ([A], [A, B], [A, B, C], [B, C]):
        save(cfg, "Mix", *files)
    before = [it["tracks"] for it in versions(cfg, capsys)]
    for _ in range(4):
        assert cli(cfg, "-q", "undo", "Mix") == 0
    assert [it["tracks"] for it in versions(cfg, capsys)] == before

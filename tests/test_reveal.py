"""`musicctl reveal`: a song in the file manager of the desktop."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from musicctl.core.config import MusicConfig
from musicctl.platform.posix import file_manager
from tests.conftest import on_linux
from tests.test_playlist_command import A, call

pytestmark = on_linux("#40: a song in the Explorer")


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """What the desktop is asked; nobody is on the bus."""
    calls: list[tuple[str, ...]] = []

    def bus(*args: str) -> None:
        calls.append(args)
        raise OSError("no file manager")

    def run(args: list[str], **_: Any) -> None:
        calls.append(tuple(args))

    monkeypatch.setattr(file_manager, "busctl", bus)
    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_the_file_manager_selects_the_file(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(file_manager, "busctl", lambda *args: calls.append(args))
    data = call(cfg, capsys, "reveal", A)["data"]
    assert data == {"file": A, "folder": str(cfg.tracks_dir), "selected": True}
    assert calls[0][-4:] == ("ass", "1", (cfg.tracks_dir / A).as_uri(), "")


def test_without_one_the_folder_opens(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], asked: list[tuple[str, ...]]
) -> None:
    assert call(cfg, capsys, "reveal", A)["data"]["selected"] is False
    assert asked[-1] == ("xdg-open", str(cfg.tracks_dir))


def test_a_dry_run_and_a_missing_file_open_nothing(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], asked: list[tuple[str, ...]]
) -> None:
    call(cfg, capsys, "-n", "reveal", A)
    assert "no such file" in call(cfg, capsys, "reveal", "Gone.mp3", code=1)["error"]["message"]
    assert asked == []


def test_no_way_to_open_it_is_an_error(monkeypatch: pytest.MonkeyPatch, asked: list[tuple[str, ...]]) -> None:
    def run(*_: Any, **__: Any) -> None:
        raise FileNotFoundError("xdg-open")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(file_manager.MusicctlError, match="Cannot open the folder"):
        file_manager.reveal(Path("/music/a.mp3"))

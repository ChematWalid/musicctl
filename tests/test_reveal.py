"""`musicctl reveal`: a song in the file manager of the desktop."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from musicctl.commands import reveal as command
from musicctl.core.config import MusicConfig
from musicctl.errors import MusicctlError
from tests.conftest import on_linux
from tests.test_playlist_command import A, call

if sys.platform != "win32":
    from musicctl.platform.posix import file_manager

desktop = on_linux("the Explorer has its own tests")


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


@desktop
def test_the_file_manager_selects_the_file(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(file_manager, "busctl", lambda *args: calls.append(args))
    data = call(cfg, capsys, "reveal", A)["data"]
    assert data == {"file": A, "folder": str(cfg.tracks_dir), "selected": True}
    assert calls[0][-4:] == ("ass", "1", (cfg.tracks_dir / A).as_uri(), "")


@desktop
def test_without_one_the_folder_opens(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], asked: list[tuple[str, ...]]
) -> None:
    assert call(cfg, capsys, "reveal", A)["data"]["selected"] is False
    assert asked[-1] == ("xdg-open", str(cfg.tracks_dir))


def test_a_dry_run_and_a_missing_file_open_nothing(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[Path] = []
    monkeypatch.setattr(command, "reveal", asked.append)
    call(cfg, capsys, "-n", "reveal", A)
    assert "no such file" in call(cfg, capsys, "reveal", "Gone.mp3", code=1)["error"]["message"]
    assert asked == []


@desktop
def test_no_way_to_open_it_is_an_error(monkeypatch: pytest.MonkeyPatch, asked: list[tuple[str, ...]]) -> None:
    def run(*_: Any, **__: Any) -> None:
        raise FileNotFoundError("xdg-open")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(MusicctlError, match="Cannot open the folder"):
        file_manager.reveal(Path("/music/a.mp3"))


@pytest.mark.skipif(sys.platform != "win32", reason="the Explorer")
def test_the_explorer_selects_the_file(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    name = "Björk, & 雪 - (Live) 'One'.mp3"
    (cfg.tracks_dir / name).write_bytes(b"x")
    assert call(cfg, capsys, "reveal", name)["data"]["selected"] is True


@pytest.mark.skipif(sys.platform != "win32", reason="the Explorer")
def test_the_explorer_does_not_know_a_file_that_is_gone(tmp_path: Path) -> None:
    from musicctl.platform.file_manager import reveal

    with pytest.raises(MusicctlError, match="Cannot open the folder"):
        reveal(tmp_path / "gone" / "a.mp3")

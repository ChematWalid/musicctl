"""The command is as new as the release and the GUI is not, as after `git pull` in a clone."""

from __future__ import annotations

from pathlib import Path

import pytest

from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.updates import gui, installed, kinds, memory, with_setup
from tarab.updates.release import Release
from tests.updates.conftest import Ask
from tests.updates.releases import GUI, INSTALL, NEW, SETUP, WHEEL, Computer, GitHub, packed, script
from tests.updates.test_by_itself import asked, found, set_mode

__all__ = ["asked", "found"]

BEFORE = "98.0.0"
ARCHIVE = f"{GUI}.tar.gz"
ONLY_THE_GUI_IS_NEW = ("old", NEW)
"""The made-up command says `old` until somebody replaces it."""


@pytest.fixture(autouse=True)
def old_gui(computer: Computer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(installed, "__version__", NEW)
    computer.gui_is(BEFORE)


@pytest.fixture(params=["uv", "checkout", "other"])
def kind(request: pytest.FixtureRequest, computer: Computer, tmp_path: Path) -> str:
    """The clone is none that could go forward, and pip leaves no receipt: the GUI does not need either."""
    if request.param == "checkout":
        computer.receipt(f'editable = "{tmp_path}"')
    elif request.param == "other":
        (computer.environment / "uv-receipt.toml").unlink()
    return str(request.param)


def test_it_is_offered_and_replaces_only_the_gui(
    update: Ask, computer: Computer, github: GitHub, cfg: MusicConfig, kind: str
) -> None:
    now = update("check")["data"]
    assert (now["kind"], now["installed"], now["newest"]) == (kind, BEFORE, NEW)
    assert now["is_newer"] and now["only_gui"] and now["possible"] and not now["ready"]
    assert now["size"] == len(github.files[ARCHIVE])
    assert update("get")["data"]["ready"]
    assert update("install")["data"] == {"version": NEW, "done": True}
    assert computer.versions == ONLY_THE_GUI_IS_NEW and computer.left_over == []
    assert WHEEL not in github.names and not (computer.programs / "uv.json").exists()
    assert [it.name for it in (memory.folder(cfg.state_dir) / NEW).iterdir()] == [ARCHIVE]
    after = update("check")["data"]
    assert (after["is_newer"], after["only_gui"], after["installed"]) == (False, False, NEW)
    assert "no newer version" in update("install")["error"]["message"]


def test_the_command_says_which_of_the_two_is_old(
    update: Ask, computer: Computer, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["-c", str(cfg.path), "-n", "update"]) == 0
    assert f"The command is up to date, but the GUI is {BEFORE}." in capsys.readouterr().out
    assert main(["-c", str(cfg.path), "update", "--yes"]) == 0
    assert computer.versions == ONLY_THE_GUI_IS_NEW


def test_a_dry_run_offers_it_and_changes_nothing(update: Ask, computer: Computer) -> None:
    for action in ("now", "check", "get", "install"):
        assert update("-n", action)["data"]["only_gui"]
    assert computer.versions == ("old", BEFORE)


def test_the_timer_does_it_too(update: Ask, computer: Computer, cfg: MusicConfig, asked: Path) -> None:
    set_mode(cfg, "auto")
    assert update("install", "--if-idle")["data"] == {"version": NEW, "done": True}
    assert computer.versions == ONLY_THE_GUI_IS_NEW
    assert not update("install", "--if-idle")["data"]["is_newer"]


@pytest.mark.parametrize("does", ["exit 1", f"{INSTALL}; exit 1", "exit 0"])
def test_after_an_error_the_gui_before_is_there_and_the_reason_is_told(
    update: Ask, computer: Computer, github: GitHub, does: str
) -> None:
    github.files[ARCHIVE] = packed(does)
    assert not update("install")["ok"]
    assert computer.versions == ("old", BEFORE) and update("check")["data"]["failed"]


def test_one_that_was_stopped_is_told(update: Ask, computer: Computer, cfg: MusicConfig) -> None:
    attempt = memory.Attempt(NEW, "somebody 999999999 1")
    memory.change(cfg.state_dir, lambda known: memory.Known(attempt=attempt))
    assert f"{BEFORE} is still here" in update("check")["data"]["failed"]


@pytest.mark.parametrize("says", [NEW, "99.0.1", "", "old", "none"])
def test_one_of_the_same_version_or_none_changes_nothing(update: Ask, computer: Computer, says: str) -> None:
    computer.gui_is(says)
    if says == "none":
        computer.gui.unlink()
    now = update("check")["data"]
    assert (now["is_newer"], now["only_gui"], now["installed"]) == (False, False, NEW)
    assert "no newer version" in update("install")["error"]["message"]


def test_one_that_does_not_answer_holds_nothing_up(
    update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gui, "LONGEST_ANSWER", 0.2)
    script(computer.gui, "#!/bin/sh\nread answer < /dev/zero\n")
    assert not update("check")["data"]["is_newer"]


def test_when_both_are_old_both_are_replaced(
    update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(installed, "__version__", "98.0.1")
    now = update("check")["data"]
    assert now["is_newer"] and not now["only_gui"]
    assert update("install")["ok"] and computer.versions == (NEW, NEW)


def test_it_is_asked_once_and_only_when_updates_are_looked_at(
    update: Ask, computer: Computer, cfg: MusicConfig, tmp_path: Path
) -> None:
    script(computer.gui, f"#!/bin/sh\necho asked >> '{tmp_path}/times'\necho tarab-gui {BEFORE}\n")
    assert main(["-c", str(cfg.path), "-q", "config", "options"]) == 0
    assert not (tmp_path / "times").exists()
    update("check")
    update("check")
    assert (tmp_path / "times").read_text() == "asked\n"


def test_the_gui_of_musicctl_counts_too(update: Ask, computer: Computer) -> None:
    computer.gui.rename(computer.links / "musicctl-gui")
    assert update("check")["data"]["only_gui"]
    assert update("install")["ok"] and computer.versions == ONLY_THE_GUI_IS_NEW


def test_the_installer_of_windows_replaces_both(
    update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(with_setup, "SETUP", "tarab-{}-windows-setup.exe")
    monkeypatch.setattr(kinds, "present", lambda: kinds.WINDOWS)
    now = update("check")["data"]
    assert now["is_newer"] and now["only_gui"] and now["size"] == len(b"setup")
    assert update("get")["data"]["ready"]
    assert kinds.to_update(Release(NEW)).files(Release(NEW)) == [SETUP]

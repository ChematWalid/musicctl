"""`musicctl update install`: both are new or both are old, whatever happens in between. No network, no real uv."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from musicctl import __version__
from musicctl.cli import main
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig
from musicctl.core.lock import LOCK_FILENAME, library_lock
from musicctl.platform.processes import identity
from musicctl.updates import idle, installing, kinds, memory, swap, with_setup, with_uv
from musicctl.updates.mark import MARK
from tests.updates.conftest import Ask
from tests.updates.releases import GUI, INSTALL, NEW, SETUP, WHEEL, Computer, GitHub, packed

OLD, BOTH_NEW = ("old", "old"), (NEW, NEW)
ENDED = "somebody 999999999 1"
"""The identity of a process that is not there."""


def gui_whose_script(github: GitHub, does: str) -> None:
    github.files[f"{GUI}.tar.gz"] = packed(does)


def why_not(update: Ask) -> str:
    """Why the release as it is now cannot be installed."""
    update("check")
    return str(update("install")["error"]["message"])


def test_the_command_and_the_gui_are_new_and_nothing_is_left(
    update: Ask, computer: Computer, cfg: MusicConfig
) -> None:
    assert update("install")["data"] == {"version": NEW, "done": True}
    assert computer.versions == BOTH_NEW and computer.left_over == []
    told = computer.uv_was_told
    assert told[:-1] == ["tool", "install", "--force", "--python", "3.13", "--with", "idna>=3"]
    assert told[-1] == f"musicctl @ {(memory.folder(cfg.state_dir) / NEW / WHEEL).as_uri()}"
    [entry] = ActivityLog(cfg.state_dir).entries()
    assert (entry.title, entry.state) == (f"Updated musicctl: {NEW}", "done")


def test_the_new_environment_knows_nothing_of_where_it_was_made(update: Ask, computer: Computer) -> None:
    update("install")
    texts = [it.read_text() for it in computer.environment.rglob("*") if it.is_file()]
    assert len(texts) == 3 and not any(swap.STAGE in text for text in texts)
    assert f"# {computer.environment}/bin/python" in "".join(texts)
    assert f'install-path = "{computer.links}/musicctl"' in "".join(texts)


def test_a_command_that_is_new_is_there_too(update: Ask, computer: Computer) -> None:
    update("install")
    assert (computer.links / "musicctl-more").resolve() == computer.environment / "bin/musicctl-more"


def test_without_a_gui_none_is_installed(update: Ask, computer: Computer) -> None:
    computer.gui.unlink()
    assert update("install")["ok"] and not computer.gui.exists()


def test_what_was_got_needs_no_network(
    update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    update("get")
    monkeypatch.setenv("MUSICCTL_RELEASES", "http://127.0.0.1:9")
    assert update("install")["ok"] and computer.versions == BOTH_NEW


@pytest.mark.parametrize(
    ("does", "why"),
    [
        ("echo no room >&2; exit 1", "no room"),
        (f"{INSTALL}; echo too late >&2; exit 1", "too late"),
        ("exit 0", "The GUI is not"),
    ],
    ids=["before the GUI", "after the GUI", "not the new GUI"],
)
def test_when_the_gui_fails_both_are_as_before(
    update: Ask, computer: Computer, github: GitHub, does: str, why: str
) -> None:
    gui_whose_script(github, does)
    assert why in update("install")["error"]["message"]
    assert computer.versions == OLD and computer.left_over == []
    assert why in update("check")["data"]["failed"]
    gui_whose_script(github, INSTALL)
    update("check")
    assert update("install")["ok"] and update("check")["data"]["failed"] == ""


def test_what_cannot_be_made_or_does_not_run_changes_nothing(
    update: Ask, computer: Computer, github: GitHub
) -> None:
    (computer.programs / "uv-fails").touch()
    assert "No solution found" in why_not(update)
    (computer.programs / "uv-fails").unlink()
    github.files[f"{GUI}.tar.gz"] = packed(version="98.0.0")
    assert "98.0.0" in why_not(update)
    github.files[f"{GUI}.tar.gz"] = packed(name="../../evil")
    assert "cannot be unpacked" in why_not(update)
    github.files[f"{GUI}.tar.gz"] = packed()
    (computer.programs / "uv").unlink()
    assert "uv is needed" in why_not(update)
    assert computer.versions == OLD and computer.left_over == []


def test_options_of_uv_that_would_be_lost_are_named(update: Ask, computer: Computer) -> None:
    computer.receipt(more='constraints = [{ name = "idna", specifier = "<4" }]')
    now = update("check")["data"]
    assert not now["possible"] and "constraints" in now["why_not"]


@pytest.mark.parametrize("wrote_the_gui", [False, True])
def test_a_program_that_was_killed_is_repaired_by_the_next_one(
    update: Ask,
    computer: Computer,
    cfg: MusicConfig,
    monkeypatch: pytest.MonkeyPatch,
    wrote_the_gui: bool,
) -> None:
    """A killed process undoes nothing: here nothing is undone, and the one that did it is not there any more."""
    update("get")
    began: list[list[str]] = []

    def killed(version: str) -> None:
        if wrote_the_gui:
            real(version)
        raise SystemExit(137)

    real = with_uv.put_gui
    monkeypatch.setattr(with_uv, "put_gui", killed)
    monkeypatch.setattr(os, "execv", lambda program, words: began.append(words))
    with monkeypatch.context() as dead:
        dead.setattr(swap, "_undo", lambda step: None)
        dead.setattr(swap, "identity", lambda pid: ENDED)
        with pytest.raises(SystemExit):
            update("install")
    memory.change(
        cfg.state_dir, lambda known: memory.Known(known.release, attempt=memory.Attempt(NEW, ENDED))
    )
    assert computer.versions == (NEW, NEW if wrote_the_gui else "old")
    assert "stopped" in update("check")["data"]["failed"]
    assert computer.versions == OLD and computer.left_over == []
    assert began == [[sys.executable, "-m", "musicctl", "-c", str(cfg.path), "--json", "update", "check"]]


def test_what_was_only_not_tidied_up_is_kept(
    update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new musicctl, with the new GUI, finds the mark."""
    with monkeypatch.context() as dead:
        dead.setattr(swap, "_finish", lambda: None)
        dead.setattr(swap, "identity", lambda pid: ENDED)
        update("install")
    assert computer.left_over
    monkeypatch.setattr(swap, "__version__", NEW)
    assert swap.repair() and computer.versions == BOTH_NEW and computer.left_over == []
    assert not swap.repair()


def test_nobody_repairs_an_update_that_goes_on(computer: Computer) -> None:
    mark = {"version": NEW, "process": identity(os.getpid())}
    (computer.environment / MARK).write_text(json.dumps(mark))
    assert not swap.repair() and computer.left_over


def test_a_repair_that_fails_is_told_and_the_command_runs(
    computer: Computer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fails() -> bool:
        raise PermissionError("not allowed")

    (computer.environment / MARK).touch()
    monkeypatch.setattr(swap, "repair", fails)
    with pytest.raises(SystemExit):
        main(["--version"])
    told = capsys.readouterr()
    assert "not allowed" in told.err and __version__ in told.out


def test_folders_trade_places_also_where_there_is_no_single_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(swap, "trade", lambda one, other: False)
    one, other = tmp_path / "one", tmp_path / "other"
    for folder in (one, other):
        folder.mkdir()
        (folder / folder.name).touch()
    swap.trade_places(one, other)
    assert (one / "other").exists() and (other / "one").exists() and len(list(tmp_path.iterdir())) == 2


def test_it_waits_for_nobody_who_changes_the_library_and_says_who(
    update: Ask, computer: Computer, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = ActivityLog(cfg.state_dir).start("terminal", "musicctl sync spotify", "Sync Spotify")
    refused = update("install")["error"]
    assert "Sync Spotify" in refused["message"] and refused["exit_code"] == 3
    ActivityLog(cfg.state_dir).finish(entry, "done", 1.0, None, None)
    with library_lock(cfg.state_dir, filename=LOCK_FILENAME):
        assert "busy" in update("install")["error"]["message"]
    with library_lock(cfg.state_dir, filename=installing.LOCK_FILENAME):
        assert "already running" in update("install")["error"]["message"]
    monkeypatch.setattr(idle, "running", lambda program: [1])
    assert "The GUI is open" in update("install")["error"]["message"]
    assert computer.versions == OLD


@pytest.mark.parametrize("fails", [False, True])
def test_it_waits_for_the_gui_and_opens_it_whatever_happened(
    update: Ask,
    computer: Computer,
    cfg: MusicConfig,
    github: GitHub,
    monkeypatch: pytest.MonkeyPatch,
    fails: bool,
) -> None:
    if fails:
        gui_whose_script(github, "exit 1")
    opened: list[list[str]] = []
    monkeypatch.setattr(installing, "start_apart", lambda command, folder: opened.append(command))
    gui = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    monkeypatch.setattr(installing.time, "sleep", lambda seconds: gui.communicate())
    assert update("install", "--after", str(gui.pid), "--open-gui")["ok"] is not fails
    assert gui.poll() == 0 and opened == [[str(computer.gui), "--config", str(cfg.path)]]
    assert computer.versions == (OLD if fails else BOTH_NEW)


def test_the_gui_gets_the_config_only_when_there_is_another_one(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)
    assert installing.gui_command(None) == [str(installing.gui())]
    assert installing.gui_command(Path("mine.toml"))[1:] == ["--config", str(tmp_path / "mine.toml")]


def test_a_gui_that_does_not_close_changes_nothing_and_is_told(
    update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(installing, "LONGEST_END", 0.0)
    assert "did not close" in update("install", "--after", str(os.getpid()))["error"]["message"]
    assert "did not close" in update("check")["data"]["failed"] and computer.versions == OLD


def test_the_files_of_other_versions_go(update: Ask, computer: Computer, cfg: MusicConfig) -> None:
    folder = memory.folder(cfg.state_dir)
    for version in ("98.0.0", __version__):
        (folder / version).mkdir(parents=True)
    update("get")
    assert {it.name for it in folder.iterdir() if it.is_dir()} == {__version__, NEW}
    update("install")
    assert {it.name for it in folder.iterdir() if it.is_dir()} == {NEW}


def test_now_asks_only_in_a_terminal(
    update: Ask, computer: Computer, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    class Terminal:
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr("sys.stdin", Terminal())
    monkeypatch.setattr("builtins.input", lambda text: "n")
    assert main(["-c", str(cfg.path), "update"]) == 1
    assert "A **song**" in capsys.readouterr().out and computer.versions == OLD
    assert main(["-c", str(cfg.path), "-n", "update"]) == 0 and computer.versions == OLD
    assert main(["-c", str(cfg.path), "update", "--yes"]) == 0 and computer.versions == BOTH_NEW


def test_links_to_nowhere_in_the_folder_of_the_commands_are_replaced(update: Ask, computer: Computer) -> None:
    more = computer.links / "musicctl-more"
    more.symlink_to("/nowhere")
    assert update("install")["data"]["done"] and computer.versions == BOTH_NEW
    assert more.exists() and computer.left_over == []


def test_an_error_takes_the_links_of_new_commands_away(
    update: Ask, computer: Computer, github: GitHub
) -> None:
    gui_whose_script(github, "exit 1")
    assert not update("install")["ok"]
    assert not (computer.links / "musicctl-more").is_symlink() and computer.versions == OLD


def test_a_name_of_the_stage_in_another_form_is_refused(
    update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(swap, "_names", lambda places: {b"nothing": b"else"})
    assert "something unknown" in update("install")["error"]["message"]
    assert computer.versions == OLD and computer.left_over == []


@pytest.mark.parametrize("where", ["refuse_if_busy", "_nothing_changes"])
def test_an_error_between_trying_and_putting_in_place_leaves_nothing(
    update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    def full(*_: object) -> None:
        if (computer.tools / swap.STAGE).exists():
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(installing, where, full)
    assert not update("install")["ok"]
    assert computer.left_over == [] and computer.versions == OLD


@pytest.fixture
def setup(computer: Computer, monkeypatch: pytest.MonkeyPatch, cfg: MusicConfig) -> Path:
    """musicctl was installed by an installer; the next one is a script that says how it ends."""

    def command(setup: Path, ended: Path, open_gui: Sequence[str]) -> list[str]:
        assert setup == memory.folder(cfg.state_dir) / NEW / SETUP
        assert open_gui == [str(computer.gui), "--config", str(cfg.path)]
        return [str(computer.programs / "sh"), "-c", f"read wait < {fifo}; echo 5 > {ended}"]

    fifo = computer.programs / "fifo"
    os.mkfifo(fifo)
    monkeypatch.setattr(with_setup, "SETUP", "musicctl-{}-windows-setup.exe")
    monkeypatch.setattr(with_setup, "setup_command", command)
    monkeypatch.setattr(kinds, "present", lambda: kinds.WINDOWS)
    monkeypatch.setattr(installing, "present", lambda: kinds.WINDOWS)
    return fifo


def test_an_installer_goes_on_alone_and_how_it_went_is_known_afterwards(
    update: Ask, cfg: MusicConfig, setup: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(installing, "start_apart", lambda command, folder: opened.append("GUI"))
    monkeypatch.setattr("musicctl.updates.looking.present", lambda: kinds.WINDOWS)
    monkeypatch.setattr("musicctl.commands.update.present", lambda: kinds.WINDOWS)
    assert update("install", "--open-gui")["data"] == {"version": NEW, "done": False}
    assert update("check")["data"]["failed"] == "" and update("seen")["data"]["failed"] == ""
    attempt = memory.load(cfg.state_dir).attempt
    assert attempt and attempt.goes_on
    second = update("install", "--open-gui")["error"]
    assert "installer" in second["message"] and second["exit_code"] == 3
    assert memory.load(cfg.state_dir).attempt == attempt and opened == []
    assert update("check")["data"]["failed"] == ""
    setup.write_text("go on\n")
    os.waitpid(int(attempt.process.split()[1]), 0)
    assert "ended with 5" in update("check")["data"]["failed"]
    with monkeypatch.context() as updated:
        updated.setattr("musicctl.updates.looking.__version__", NEW)
        assert update("check")["data"]["failed"] == ""
    assert update("seen")["data"]["failed"] == ""

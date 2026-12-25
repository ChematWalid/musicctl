"""`update.mode` auto: the timer and the setting go together, and nothing is disturbed."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.core import config
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig
from musicctl.core.lock import library_lock
from musicctl.errors import MusicctlError
from musicctl.platform.processes import identity
from musicctl.services import timers
from musicctl.services.control import actions
from musicctl.services.control.state import Status
from musicctl.settings.choices import update_modes
from musicctl.updates import files, idle, memory
from tests.conftest import executable, wait_for
from tests.test_timer_watch import SYSTEMCTL
from tests.updates.conftest import Ask
from tests.updates.releases import NEW, Computer

OLD, BOTH_NEW = ("old", "old"), (NEW, NEW)
TIMER = "musicctl-update.timer"


@pytest.fixture
def asked(computer: Computer) -> Path:
    """What a made-up `systemctl` was asked."""
    program = computer.programs / "systemctl"
    program.write_text(SYSTEMCTL.format(python=sys.executable, folder=computer.programs))
    executable(program)
    return computer.programs / "asked"


@pytest.fixture(autouse=True)
def found(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    """The config of the tests is the one that musicctl finds by itself; all name it with `-c`, as timers do."""
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", cfg.path)


def set_mode(cfg: MusicConfig, mode: str) -> int:
    return main(["-c", str(cfg.path), "-q", "config", "set", "update.mode", mode])


def units() -> dict[str, str]:
    folder = Path("~/.config/systemd/user").expanduser()
    return {it.name: it.read_text() for it in folder.glob("musicctl-update.*")}


def by_hand(cfg: MusicConfig, mode: str) -> None:
    """Change the setting as an editor does."""
    assert cfg.path
    text = cfg.path.read_text().partition("\n[update]")[0]
    cfg.path.write_text(f'{text}\n[update]\nmode = "{mode}"\n')


def test_the_setting_turns_the_timer_on_and_off(cfg: MusicConfig, asked: Path) -> None:
    assert set_mode(cfg, "auto") == 0
    assert f'"-c" "{cfg.path}" update install --if-idle\n' in units()["musicctl-update.service"]
    assert "OnCalendar=daily" in units()[TIMER] and f"enable --now {TIMER}" in asked.read_text()
    assert set_mode(cfg, "ask") == 0 and units() == {}
    assert set_mode(cfg, "auto") == 0 and units()
    assert main(["-c", str(cfg.path), "-q", "config", "unset", "update.mode"]) == 0 and units() == {}
    assert main(["-c", str(cfg.path), "-q", "-n", "config", "set", "update.mode", "auto"]) == 0
    assert units() == {}


def test_a_change_by_hand_is_followed_at_the_next_look(cfg: MusicConfig, asked: Path, update: Ask) -> None:
    by_hand(cfg, "auto")
    update("check", "--if-due")
    assert units()
    by_hand(cfg, "off")
    update("check", "--if-due")
    assert units() == {}


def test_another_config_leaves_the_timer_alone(
    cfg: MusicConfig, asked: Path, update: Ask, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_mode(cfg, "auto")
    assert cfg.path
    before, other = units(), tmp_path / "other.toml"
    other.write_text(cfg.path.read_text().partition("\n[update]")[0])
    assert main(["-c", str(other), "update", "check"]) == 0 and units() == before
    assert main(["-c", str(other), "config", "set", "update.mode", "off"]) == 0 and units() == before
    text = other.read_text()
    assert main(["-c", str(other), "config", "set", "update.mode", "auto"]) == 1
    assert str(cfg.path) in capsys.readouterr().err and other.read_text() == text and units() == before


@pytest.mark.parametrize("which", ["plain", "behind a link", "the older place"])
def test_the_default_config_keeps_its_timer_when_it_is_named(
    cfg: MusicConfig,
    asked: Path,
    update: Ask,
    computer: Computer,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    which: str,
) -> None:
    if which == "behind a link":
        (tmp_path / "link.toml").symlink_to(str(cfg.path))
        monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", tmp_path / "link.toml")
    elif which == "the older place":
        monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", tmp_path / "none.toml")
        monkeypatch.setattr(config, "LEGACY_CONFIG_PATH", cfg.path)
    set_mode(cfg, "auto")
    assert update("check")["ok"] and units()
    assert update("install", "--if-idle")["data"]["done"] and computer.versions == BOTH_NEW
    assert units() and "KillMode=mixed" in units()["musicctl-update.service"]


def test_a_timer_that_the_setting_does_not_want_ends_itself(
    cfg: MusicConfig, asked: Path, update: Ask, computer: Computer
) -> None:
    set_mode(cfg, "auto")
    by_hand(cfg, "ask")
    assert update("install", "--if-idle")["ok"]
    assert units() == {} and computer.versions == OLD


def test_without_timers_the_setting_stays_as_it_was(
    cfg: MusicConfig, computer: Computer, update: Ask, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cfg.path
    before = cfg.path.read_text()
    assert set_mode(cfg, "auto") == 1 and cfg.path.read_text() == before
    assert "`musicctl update` looks" in capsys.readouterr().err
    assert set_mode(cfg, "off") == 0
    by_hand(cfg, "auto")
    looked = update("check")
    assert looked["ok"] and "cannot update by itself" in looked["meta"]["warnings"][0]


def test_a_value_that_means_nothing_is_named(cfg: MusicConfig, update: Ask) -> None:
    by_hand(cfg, "sometimes")
    assert update("check")["error"]["setting"] == "update.mode"


def test_the_timer_belongs_to_the_setting_alone(cfg: MusicConfig, asked: Path) -> None:
    def timer(*words: str) -> int:
        return main(["-c", str(cfg.path), "-q", "timer", *words])

    set_mode(cfg, "auto")
    assert timer("disable", "update") == timer("enable", "update") == 2 and units()
    assert timer("status", "update") == 0
    assert timer("disable", "all") == 0 and units() == {}


@pytest.mark.parametrize("what", ["gui", "run", "lock", "music", "skipped", "clone"])
def test_it_does_nothing_at_a_wrong_moment_and_all_at_a_right_one(
    cfg: MusicConfig,
    asked: Path,
    update: Ask,
    computer: Computer,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    set_mode(cfg, "auto")
    with monkeypatch.context() as now, library_lock(cfg.state_dir, filename="other.lock") as other:
        match what:
            case "gui":
                now.setattr(idle, "running", lambda program: [1])
            case "run":
                ActivityLog(cfg.state_dir).start("terminal", "musicctl sync", "Sync")
            case "lock":
                now.setattr(idle, "LOCK_FILENAME", other.name)
            case "music":
                now.setattr(idle, "anything_plays", lambda cfg: True)
            case "skipped":
                update("skip", NEW)
            case _:
                now.setattr(
                    "musicctl.commands.update.looking.why_not", lambda kind, known: "Files are changed."
                )
        done = update("install", "--if-idle")
        assert done["ok"] and done["data"]["is_newer"] and computer.versions == OLD
        assert update("check", "--if-due")["data"]["failed"] == ""
    (cfg.state_dir / "activity.jsonl").unlink(missing_ok=True)
    memory.change(cfg.state_dir, lambda known: memory.Known())
    assert update("install", "--if-idle")["data"] == {"version": NEW, "done": True}
    assert computer.versions == BOTH_NEW


def test_what_fails_is_tried_a_few_times_further_apart_until_there_is_a_newer_version(
    cfg: MusicConfig, asked: Path, update: Ask, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_mode(cfg, "auto")
    tried: list[int] = []

    def no_space(*_: object) -> None:
        tried.append(day)
        raise MusicctlError("No space is left.")

    def a_day_later(known: memory.Known) -> memory.Known:
        last = known.tried and datetime.fromisoformat(known.tried.last) - timedelta(days=1)
        return replace(known, tried=known.tried and replace(known.tried, last=str(last)))

    with monkeypatch.context() as now:
        now.setattr(files, "get", no_space)
        for day in range(40):
            for _ in range(2):
                assert update("install", "--if-idle")["ok"] is (tried[-1:] != [day] or _ == 1)
            assert (memory.load(cfg.state_dir).failed != "") is (tried[-1] == day)
            update("seen")
            memory.change(cfg.state_dir, a_day_later)
        assert tried == [0, 1, 4, 11]
        assert not update("install")["ok"] and len(tried) == 5
    assert update("install", "--if-idle")["data"]["is_newer"] and computer.versions == OLD
    memory.change(
        cfg.state_dir,
        lambda known: replace(known, tried=known.tried and replace(known.tried, version="0.4.1")),
    )
    assert update("install", "--if-idle")["data"]["done"] and computer.versions == BOTH_NEW


def test_a_strange_answer_to_the_timer_is_no_failed_update(
    cfg: MusicConfig, asked: Path, update: Ask, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_mode(cfg, "auto")

    def strange() -> None:
        raise MusicctlError("A page of a proxy.")

    monkeypatch.setattr("musicctl.updates.looking.release.newest", strange)
    assert not update("install", "--if-idle")["ok"] and memory.load(cfg.state_dir).failed == ""


KILLED = """
import os, sys, time
from pathlib import Path
from musicctl.core.activity import ActivityLog
from musicctl.core.lock import library_lock
from musicctl.errors import MusicctlError
folder = Path(sys.argv[1])
ActivityLog(folder).start("terminal", "musicctl sync", "Sync")
with library_lock(folder):
    print(os.getpid(), flush=True)
    time.sleep(600)
"""


def test_a_program_that_was_killed_holds_nothing_up(cfg: MusicConfig) -> None:
    with subprocess.Popen(
        [sys.executable, "-c", KILLED, str(cfg.state_dir)], stdout=subprocess.PIPE, text=True
    ) as program:
        assert program.stdout
        pid = int(program.stdout.readline())
        assert idle.what_runs(cfg) == "Sync"
        program.kill()
    wait_for(lambda: not identity(pid))
    assert idle.what_runs(cfg) == ""


def test_where_no_system_can_tell_what_was_killed_a_day_is_the_longest(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("musicctl.core.activity.identity", lambda pid: "")
    ActivityLog(cfg.state_dir).start("terminal", "musicctl sync", "Sync")
    assert idle.what_runs(cfg) == "Sync"
    tomorrow = time.time() + idle.LONGEST_RUN + 60
    monkeypatch.setattr("musicctl.core.activity.time.time", lambda: tomorrow)
    assert idle.what_runs(cfg) == ""


def test_music_that_plays_is_noticed_in_every_player(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Player:
        name, pid = "mpv", 1

        def __init__(self, state: str) -> None:
            self.state = state

        def status(self) -> Status:
            if self.state == "silent":
                raise actions.MusicctlError("no answer")
            return Status(state=self.state)  # type: ignore[arg-type]

    for states, plays in ((("paused", "playing"), True), (("paused", "stopped"), False), (("silent",), True)):
        monkeypatch.setattr(actions, "started_players", lambda cfg, every_library: [])
        monkeypatch.setattr(actions, "on_bus", lambda cfg, name, started, all=states: list(map(Player, all)))
        assert actions.anything_plays(cfg) is plays


def test_what_runs_all_the_time_starts_again_with_the_new_version(
    cfg: MusicConfig, asked: Path, update: Ask, computer: Computer
) -> None:
    """The one that the system runs; one of a terminal goes on, and one that is off stays so."""
    assert main(["-c", str(cfg.path), "-q", "timer", "enable", "watch"]) == 0
    with library_lock(cfg.state_dir, filename=timers.TIMERS["watch"].lock):
        update("install")
        assert "restart" not in asked.read_text()
        (computer.environment / "musicctl-old").touch()
        (computer.programs / "pid").write_text(str(os.getpid()))
        assert timers.restart_steady(cfg) == ["watch"]
    assert asked.read_text().count("restart musicctl-watch.service") == 1
    assert "musicctl-phone" not in asked.read_text().partition("restart")[2]


def test_who_cannot_update_cannot_choose_it(cfg: MusicConfig, computer: Computer) -> None:
    assert all(it.usable for it in update_modes(cfg))
    (computer.environment / "uv-receipt.toml").unlink()
    ask, auto, off = update_modes(cfg)
    assert ask.usable and off.usable and not auto.usable and "pip" in auto.why

"""`musicctl timer ... watch`: counting what is played all the time, by a service of systemd."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.lock import library_lock, lock_holder
from musicctl.errors import MusicctlError
from musicctl.platform import timers as system
from musicctl.platform.task import TaskState
from musicctl.services import timers
from musicctl.services import watch as watching
from tests.conftest import TIMERS, executable

UNIT = "musicctl-watch.service"
SYSTEMCTL = """#!{python}
import pathlib, sys
folder = pathlib.Path("{folder}")
args = [a for a in sys.argv[1:] if a != "--user"]
with (folder / "asked").open("a") as f:
    f.write(" ".join(args) + "\\n")
state = folder / "on"
if args[0] == "enable":
    state.touch()
elif args[0] == "disable":
    state.unlink(missing_ok=True)
elif args[0] == "show":
    pid = folder / "pid"
    print("UnitFileState=" + ("enabled" if state.exists() else ""))
    print("ActiveState=" + ("active" if state.exists() and not (folder / "failed").exists() else "activating"))
    print("MainPID=" + (pid.read_text() if pid.exists() else "0"))
    print("Result=success")
"""


@pytest.fixture
def systemctl(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with a fake `systemctl` in PATH: what it was `asked`, and the `pid` of the service."""
    if sys.platform == "win32":
        pytest.skip(TIMERS)
    folder = sandbox / "bin"
    folder.mkdir()
    program = folder / "systemctl"
    program.write_text(SYSTEMCTL.format(python=sys.executable, folder=folder))
    executable(program)
    monkeypatch.setenv("PATH", str(folder))
    return folder


def timer(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], action: str) -> dict[str, Any]:
    capsys.readouterr()
    assert main(["-c", str(cfg.path), "--json", "timer", action, "watch"]) == 0
    found: dict[str, Any] = json.loads(capsys.readouterr().out)["data"]
    return found


def units() -> dict[str, str]:
    folder = Path("~/.config/systemd/user").expanduser()
    return {str(path.relative_to(folder)): path.read_text() for path in folder.rglob("*") if path.is_file()}


def test_it_is_written_only_when_asked_for(
    cfg: MusicConfig, systemctl: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    now = timer(cfg, capsys, "status")
    assert (now["enabled"], now["running"]) == (False, False) and units() == {}
    assert main(["-c", str(cfg.path), "-q", "-n", "timer", "enable", "watch"]) == 0 and units() == {}
    assert timer(cfg, capsys, "enable")["enabled"]
    [service] = units().values()
    assert units().keys() == {UNIT} and f'"-c" "{cfg.path}" watch --wait\n' in service
    assert "WantedBy=default.target" in service and "Restart=on-failure" in service
    asked = (systemctl / "asked").read_text()
    assert asked.index("daemon-reload") < asked.index(f"enable --now {UNIT}")
    assert not timer(cfg, capsys, "disable")["enabled"] and units() == {}
    assert main(["-c", str(cfg.path), "timer", "enable", "watch", "--at", "07:30"]) == 2


def test_a_unit_of_the_user_is_never_changed_but_runs_the_command_of_the_settings(
    cfg: MusicConfig, systemctl: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = Path("~/.config/systemd/user").expanduser()
    folder.mkdir(parents=True)
    contrib = Path(__file__).parent.parent / "contrib" / "systemd" / UNIT
    (folder / UNIT).write_text(contrib.read_text())
    mine = units()
    assert timer(cfg, capsys, "enable")["own"]
    added = units()
    assert f'"-c" "{cfg.path}" watch --wait\n' in added.pop(f"{UNIT}.d/musicctl.conf") and added == mine
    assert not timer(cfg, capsys, "disable")["enabled"] and units() == mine


def test_who_counts_now(cfg: MusicConfig, systemctl: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """
    A watcher in a terminal has this lock. When it ends, the file with the number stays, but nobody has it
    locked.
    """
    with library_lock(cfg.state_dir, filename=watching.LOCK_FILENAME):
        now = timer(cfg, capsys, "enable")
        assert (now["enabled"], now["running"], now["elsewhere"]) == (True, True, True)
        main(["-c", str(cfg.path), "timer", "status", "watch"])
        assert "started yourself" in capsys.readouterr().out
        (systemctl / "pid").write_text(str(os.getpid()))
        assert not timer(cfg, capsys, "status")["elsewhere"]
    now = timer(cfg, capsys, "status")
    assert (now["running"], now["elsewhere"], now["ok"]) == (False, False, True)
    (systemctl / "failed").touch()
    assert timer(cfg, capsys, "status")["ok"] is False
    main(["-c", str(cfg.path), "timer", "status", "watch"])
    assert "journalctl" in capsys.readouterr().out


def test_a_waiting_watcher_takes_over_and_never_counts_beside_another(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = (
        "import os, sys; from pathlib import Path; from musicctl.core.lock import library_lock\n"
        f"with library_lock(Path({str(cfg.state_dir)!r}), filename={watching.LOCK_FILENAME!r}):\n"
        "    print(os.getpid(), flush=True); sys.stdin.read()"
    )
    other = subprocess.Popen(
        [sys.executable, "-c", held], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    assert other.stdin and other.stdout and (owner := int(other.stdout.readline()))
    assert lock_holder(cfg.state_dir, watching.LOCK_FILENAME) == owner
    begun: list[int | None] = []

    def sleep(seconds: float) -> None:
        """
        While it waits, the other one ends. On Windows, the lock may be looked at for a moment, not
        held.
        """
        if seconds < 1:
            return
        assert begun == [] and seconds == watching.TAKE_OVER_SECONDS
        assert other.stdin
        other.stdin.close()
        other.wait()

    monkeypatch.setattr("musicctl.core.lock.time.sleep", sleep)
    monkeypatch.setattr(watching, "bus_players", lambda players: [])
    monkeypatch.setattr(watching, "_watch", lambda *_: begun.append(other.poll()) or 0)
    assert watching.watch(cfg, [], wait=True) == 0
    assert begun == [0]


def test_all_are_turned_off_at_once(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The installer for Windows asks for this: a list of its own could forget one."""
    off = []
    monkeypatch.setattr(system, "disable", lambda task: off.append(task.name))
    monkeypatch.setattr(system, "state", lambda task: TaskState(enabled=False, own=False))
    assert main(["-c", str(cfg.path), "--json", "timer", "disable", "all"]) == 0
    assert off == [known.unit for known in timers.TIMERS.values()]
    assert [it["name"] for it in json.loads(capsys.readouterr().out)["data"]] == list(timers.TIMERS)
    assert main(["-c", str(cfg.path), "timer", "enable", "all"]) == 2
    installer = Path(__file__).parent.parent / "packaging" / "windows" / "musicctl.iss"
    assert re.findall(r"timer disable (\w+)", installer.read_text(encoding="utf-8")) == ["all"]


def test_one_that_is_refused_keeps_no_other_on(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    off = []

    def disable(task: Any) -> None:
        if not off:
            off.append("refused")
            raise MusicctlError("systemd refused: the first")
        off.append(task.name)

    monkeypatch.setattr(system, "disable", disable)
    monkeypatch.setattr(system, "state", lambda task: TaskState(enabled=False, own=False))
    assert main(["-c", str(cfg.path), "timer", "disable", "all"]) == 1
    assert off[1:] == [known.unit for known in timers.TIMERS.values()][1:]
    assert "systemd refused: the first" in capsys.readouterr().err


@pytest.mark.parametrize(
    "words", [("timer", "disable", "all"), ("timer", "disable", "watch"), ("phone", "off")]
)
def test_all_can_be_turned_off_with_broken_settings(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, words: tuple[str, ...]
) -> None:
    """The one that uninstalls musicctl on Windows may find them so."""
    off = []
    monkeypatch.setattr(system, "disable", lambda task: off.append(task.name))
    monkeypatch.setattr(system, "state", lambda task: TaskState(enabled=False, own=False))
    assert cfg.path
    cfg.path.write_text(cfg.path.read_text() + "\nx = = 3\n")
    assert main(["-c", str(cfg.path), *words]) == 0
    assert off


def test_a_helper_of_the_service_is_not_somebody_else(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The service has the lock, and starts another program for a moment."""
    helper = os.getpid() + 1
    now = TaskState(enabled=True, ok=True, pids=(os.getpid(), helper))
    monkeypatch.setattr(system, "state", lambda task: now)
    with library_lock(cfg.state_dir, filename=watching.LOCK_FILENAME):
        assert not timers.status(cfg, "watch").elsewhere

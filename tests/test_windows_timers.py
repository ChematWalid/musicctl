"""The real Task Scheduler, with tasks that only these tests know."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig
from musicctl.core.lock import lock_holder
from musicctl.errors import MusicctlError
from musicctl.services import timers
from musicctl.services.watch import LOCK_FILENAME
from tests.conftest import wait_for

if sys.platform != "win32":
    pytest.skip("the Task Scheduler is for Windows", allow_module_level=True)

from musicctl.platform.windows import timers as system
from musicctl.platform.windows.timers import DELETE, _ask  # before the tests get another one


@pytest.fixture(autouse=True)
def own_names(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Never the tasks of who runs the tests. They are gone at the end."""
    monkeypatch.setattr(system, "_ask", _ask)
    mine = {name: replace(t, unit=f"{t.unit}-test-{os.getpid()}") for name, t in timers.TIMERS.items()}
    for name, timer in mine.items():
        monkeypatch.setitem(timers.TIMERS, name, timer)
    yield
    for name in mine:
        timers.disable(cfg, name)
        assert not timers.status(cfg, name).enabled


def timer(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], *args: str) -> dict[str, Any]:
    capsys.readouterr()
    assert main(["-c", str(cfg.path), "--json", "timer", *args]) == 0
    found: dict[str, Any] = json.loads(capsys.readouterr().out)["data"]
    return found


def test_a_daily_task_is_made_keeps_its_time_and_is_removed(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert not timer(cfg, capsys, "status", "daily")["enabled"]
    now = timer(cfg, capsys, "enable", "daily", "--at", "07:30")
    assert (now["enabled"], now["own"], now["at"], now["last"], now["ok"]) == (
        True,
        False,
        "07:30",
        None,
        None,
    )
    following = datetime.fromisoformat(now["next"])
    assert following > datetime.now().astimezone() and f"{following:%H:%M}" == "07:30"
    assert timer(cfg, capsys, "enable", "daily")["at"] == "07:30"
    assert not timer(cfg, capsys, "disable", "daily")["enabled"]
    assert timer(cfg, capsys, "enable", "daily")["at"] is None  # soon after midnight


def test_a_run_that_failed_is_told(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing was played yet, so there is nothing to recommend from. The console does not pass that on."""
    broken = replace(timers.TIMERS["daily"], command=("recommend", "--daily"))
    monkeypatch.setitem(timers.TIMERS, "daily", broken)
    timers.enable(cfg, "daily", "07:30")
    _ask(timers._task(cfg, broken), "[void]$task.Run($null)")
    log = ActivityLog(cfg.state_dir)
    [entry] = wait_for(lambda: [e for e in log.entries() if e.state != "running"])
    assert entry.origin == "timer" and entry.state == "failed"
    now = wait_for(lambda: s if (s := timers.status(cfg, "daily")).ok is not None else None)
    assert now.last and now.ok is False


def test_counting_runs_until_it_is_turned_off(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    now = timer(cfg, capsys, "enable", "watch")
    assert (now["enabled"], now["own"], now["ok"]) == (True, False, True)
    counting = wait_for(lambda: lock_holder(cfg.state_dir, LOCK_FILENAME))
    now = timer(cfg, capsys, "status", "watch")
    assert (now["running"], now["elsewhere"], now["ok"]) == (True, False, True)
    assert timer(cfg, capsys, "enable", "watch")["ok"]  # and it is not started twice
    assert lock_holder(cfg.state_dir, LOCK_FILENAME) == counting
    assert not timer(cfg, capsys, "disable", "watch")["enabled"]
    wait_for(lambda: lock_holder(cfg.state_dir, LOCK_FILENAME) is None)


def test_the_settings_win_over_a_task_of_the_user_until_they_are_off(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    name = timers.TIMERS["daily"].unit
    make = ["schtasks", "/Create", "/TN", name, "/TR", "cmd /c exit", "/SC", "DAILY", "/ST", "05:00"]
    subprocess.run(make, check=True, capture_output=True)
    try:
        now = timer(cfg, capsys, "status", "daily")
        assert (now["enabled"], now["own"], now["at"]) == (True, True, "05:00")
        for at in ("07:30", "08:15"):
            now = timer(cfg, capsys, "enable", "daily", "--at", at)
            assert (now["enabled"], now["own"], now["at"]) == (True, True, at)
        assert timer(cfg, capsys, "enable", "daily")["at"] == "08:15"
        xml = system._known(timers._task(cfg, timers.TIMERS["daily"])).xml
        assert "--headless" in xml and "recommend --daily" in xml and "<Command>cmd</Command>" not in xml
        now = timer(cfg, capsys, "disable", "daily")
        assert (now["enabled"], now["own"], now["at"]) == (False, True, "05:00")
        xml = system._known(timers._task(cfg, timers.TIMERS["daily"])).xml
        assert "<Command>cmd</Command>" in xml and "<Data>" not in xml
        assert timer(cfg, capsys, "enable", "daily")["at"] == "05:00"
    finally:
        _ask(timers._task(cfg, timers.TIMERS["daily"]), DELETE)


def test_what_the_task_scheduler_refuses_is_said(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(timers.TIMERS, "daily", replace(timers.TIMERS["daily"], delay="long"))
    with pytest.raises(MusicctlError, match=r"The Task Scheduler refused: .+"):
        timers.enable(cfg, "daily")

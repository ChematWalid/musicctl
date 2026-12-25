"""What the installer does with the version before, step by step. All of it only runs on GitHub."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).parent.parent / "packaging/windows"
SETUP = (FOLDER / "musicctl.iss").read_text(encoding="utf-8")
TASKS = (FOLDER / "tasks.pas").read_text(encoding="utf-8")
OLD = (FOLDER / "old-version.pas").read_text(encoding="utf-8")
[KEPT] = re.findall(r"^  OldVersion = '(.+)';$", OLD, re.MULTILINE)
[REPLACED] = re.findall(r"^  IsReplaced = '(.+)';$", OLD, re.MULTILINE)
on_windows = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell of Windows")


def body(code: str, name: str) -> str:
    """What the procedure `name` does."""
    [found] = re.findall(rf"^procedure {name}\b.*?^begin\n(.*?)^end;", code, re.MULTILINE | re.DOTALL)
    return str(found)


def test_the_old_version_is_forgotten_before_the_end_of_the_wait_would_put_it_back() -> None:
    """Inno Setup runs the section Run before `ssPostInstall`: an update was undone when that step forgot it."""
    run = SETUP.split("[Run]")[1].split("\n[")[0]
    [begins] = re.findall(r"Check: ReplacesAVersion; BeforeInstall: (\w+)$", run, re.MULTILINE)
    assert body(TASKS, begins).split() == ["ForgetOldVersion;", "ReleaseTasks;"]
    assert "ForgetOldVersion" not in SETUP


def constant(code: str, name: str, *values: str) -> str:
    """The text of a constant of Pascal, with `values` for %1 and so on, as `Quoted` and `FmtMessage` make it."""
    [found] = re.findall(rf"^  {name} =\n((?:    '.*\n)+)", code, re.MULTILINE)
    text = "".join(it.replace("''", "'") for it in re.findall(r"'((?:[^']|'')*)'", found))
    for number, value in enumerate(values, start=1):
        text = text.replace(f"%{number}", value.replace("'", "''"))
    return text


def put_back(app: Path) -> str:
    return constant(OLD, "PutBackOldVersion", str(app), KEPT, REPLACED)


def powershell(script: str) -> tuple[int, str]:
    """What `script` ends with and says, started as the installer does it."""
    assert '"' not in script
    done = subprocess.run(
        f'powershell.exe -NoProfile -Command "{script}"',
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return done.returncode, done.stdout.strip()


def test_a_second_setup_and_the_safety_task_know_that_one_runs() -> None:
    assert '#define Mutex "musicctl-setup"' in SETUP and "\nSetupMutex={#Mutex}\n" in SETUP
    assert "Quoted(FmtMessage(UnlessASetupRuns, ['{#Mutex}']) + TurnOnScript), SafetyTask" in TASKS
    assert TASKS.count("UnlessASetupRuns,") == 1, "the setup has the mutex itself"


def test_the_safety_task_goes_only_when_all_is_done() -> None:
    assert "-RepetitionInterval" in constant(TASKS, "TurnOffTasks")
    turns_on = constant(TASKS, "TurnOnTasks")
    assert (
        turns_on.index("'Disabled'") < turns_on.index("exit 1") < turns_on.index("Unregister-ScheduledTask")
    )
    puts_back = put_back(Path("app"))
    assert puts_back.index("::Move") < puts_back.index("exit 1") < puts_back.index("::Delete")


@pytest.fixture
def app(tmp_path: Path) -> Path:
    """A folder whose name is hard for PowerShell, in which a setup was ended: the new version is not complete."""
    folder = tmp_path / "O'Brien [1]"
    for name, text in (
        (f"{KEPT}/_internal/part", "old"),
        (f"{KEPT}/musicctl.exe", "old"),
        ("_internal/part", "new"),
    ):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    return folder


@on_windows
def test_the_old_version_is_put_back(app: Path) -> None:
    assert powershell(put_back(app) + "'done'") == (0, "done")
    assert (app / "_internal/part").read_text() == (app / "musicctl.exe").read_text() == "old"
    assert not (app / KEPT).exists()


@on_windows
def test_a_complete_new_version_stays(app: Path) -> None:
    (app / REPLACED).touch()
    assert powershell(put_back(app) + "'done'") == (0, "done")
    assert (app / "_internal/part").read_text() == "new"
    assert not (app / KEPT).exists() and not (app / REPLACED).exists()


@on_windows
def test_what_is_in_use_is_put_back_another_time(app: Path) -> None:
    with (app / "_internal/part").open():
        assert powershell(put_back(app) + "'done'") == (1, "")
        assert (app / KEPT / "_internal/part").read_text() == "old"
    assert powershell(put_back(app) + "'done'") == (0, "done")
    assert (app / "_internal/part").read_text() == "old"


@on_windows
def test_nothing_is_done_while_a_setup_has_the_mutex() -> None:
    name = f"musicctl-test-{os.getpid()}"
    guard = constant(TASKS, "UnlessASetupRuns", name)
    assert powershell(guard + "'done'") == (0, "done")
    assert powershell(f"$other = [Threading.Mutex]::new($false, '{name}'); {guard}'done'") == (0, "")

"""The order of the steps of the installer, which only runs on GitHub."""

from __future__ import annotations

import re
from pathlib import Path

FOLDER = Path(__file__).parent.parent / "packaging/windows"
SETUP = (FOLDER / "musicctl.iss").read_text(encoding="utf-8")
TASKS = (FOLDER / "tasks.pas").read_text(encoding="utf-8")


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

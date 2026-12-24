"""The tests never reach the computer of who runs them: its programs, its home."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from musicctl.platform.programs import find_program
from tests.conftest import HOME, REAL_HOME

OF_THE_SYSTEM = ("cliamp", "mpv", "systemctl", "powershell", "cmd")
LOOK = f"""
import os
from musicctl.platform.programs import find_program
print([name for name in {OF_THE_SYSTEM} if find_program(name)], os.path.expanduser("~"))
"""


def test_nothing_of_the_system_is_found_not_even_after_an_undo(monkeypatch: pytest.MonkeyPatch) -> None:
    """`undo` in a test once gave the next `library move` the real home and the real cliamp."""
    monkeypatch.undo()
    assert [name for name in OF_THE_SYSTEM if find_program(name)] == []
    assert Path.home() != REAL_HOME
    child = subprocess.run([sys.executable, "-c", LOOK], check=True, capture_output=True, encoding="utf-8")
    assert child.stdout.strip() == f"[] {Path.home()}"


def test_the_real_home_is_never_changed() -> None:
    """In a folder that is not there: without the guard, this test changes nothing either."""
    with pytest.raises(pytest.fail.Exception, match="changes"):
        (REAL_HOME / "musicctl-test" / "a").write_text("")
    with pytest.raises(pytest.fail.Exception, match="changes"):
        (REAL_HOME / "musicctl-test" / "a").mkdir()


@pytest.mark.parametrize("environment", [{HOME: str(REAL_HOME)}, {}], ids=["named", "not named"])
def test_no_program_is_started_that_knows_the_real_home(environment: dict[str, str]) -> None:
    """Without a name for it, the system tells where it is."""
    others = {name: value for name, value in os.environ.items() if name != HOME}
    with pytest.raises(pytest.fail.Exception, match="starts"):
        subprocess.run([sys.executable, "-c", ""], env=others | environment, check=True)

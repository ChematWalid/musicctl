"""The tests never reach the computer of who runs them: its programs, its home."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from tarab.platform import folders
from tarab.platform.programs import find_program
from tests import HOME, REAL_HOME
from tests.no_system_programs import network

OF_THE_SYSTEM = ("cliamp", "mpv", "systemctl", "powershell", "cmd")
LOOK = f"""
import os
from tarab.platform.programs import find_program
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
        (REAL_HOME / "tarab-test" / "a").write_text("")
    with pytest.raises(pytest.fail.Exception, match="changes"):
        (REAL_HOME / "tarab-test" / "a").mkdir()


@pytest.mark.parametrize("environment", [{HOME: str(REAL_HOME)}, {}], ids=["named", "not named"])
def test_no_program_is_started_that_knows_the_real_home(environment: dict[str, str]) -> None:
    """Without a name for it, the system tells where it is."""
    others = {name: value for name, value in os.environ.items() if name != HOME}
    with pytest.raises(pytest.fail.Exception, match="starts"):
        subprocess.run([sys.executable, "-c", ""], env=others | environment, check=True)


def noted() -> str:
    """The attempts of this test, which are forgotten: they were meant."""
    place = Path(os.environ[network.ATTEMPTS])
    text = place.read_text(encoding="utf-8")
    place.unlink()
    return text


def test_nobody_in_the_network_is_asked() -> None:
    """A name that no server has: without the guard, this test reaches nobody either."""
    with pytest.raises(network.NetworkError, match=r"tarab\.invalid"):
        socket.create_connection(("tarab.invalid", 80), timeout=1)
    with pytest.raises(network.NetworkError, match=r"192\.0\.2\.1"), socket.socket() as connection:
        connection.connect(("192.0.2.1", 80))
    assert noted().startswith("tarab.invalid, by ")


def test_a_program_that_a_test_starts_asks_nobody_either() -> None:
    look = "import socket; socket.create_connection(('tarab.invalid', 80), timeout=1)"
    child = subprocess.run([sys.executable, "-c", look], capture_output=True, encoding="utf-8")
    assert child.returncode != 0 and "NetworkError" in child.stderr
    assert noted().startswith("tarab.invalid, by ")


def test_this_computer_is_no_network() -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        socket.create_connection(("localhost", server.getsockname()[1]), timeout=20).close()


def test_folders_of_musicctl_in_the_real_home_choose_nothing() -> None:
    """Tarab looks for them when it is imported, before a test has its own home."""
    look = (
        "import os, sys, tests; from pathlib import Path; from tarab.platform import folders; "
        "print(tests.REAL_HOME, folders.TRACKS, folders.CONFIG)"
    )
    home = Path.home()
    for folder in (".config/musicctl", ".local/state/musicctl", "Music/musicctl"):
        (home / folder).mkdir(parents=True)
    root = str(Path(__file__).parents[1])
    child = subprocess.run(
        [sys.executable, "-c", look], check=True, capture_output=True, encoding="utf-8", cwd=root
    )
    assert child.stdout.strip() == f"{home} {folders.TRACKS} {folders.CONFIG}"
    assert "musicctl" not in folders.TRACKS + folders.CONFIG

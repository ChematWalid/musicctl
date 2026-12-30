"""`gui/install.sh`: what it installs over what, and what it says of the system."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.conftest import REAL_PATH, executable, on_linux

GUI = Path(__file__).parent.parent / "gui"
pytestmark = on_linux("Windows has an installer")


def script(path: Path, text: str) -> None:
    """A program that does `text`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{text}\n")
    executable(path)


@dataclass
class Computer:
    """A user with a release of the GUI, unpacked, and with the programs in `programs`."""

    release: Path
    programs: Path
    home: Path

    @property
    def gui(self) -> Path:
        return self.home / ".local/bin/tarab-gui"

    def install(self, version: str, *options: str) -> subprocess.CompletedProcess[str]:
        """What the script of the release `version` says."""
        return self.install_program(f"echo tarab-gui {version}", *options)

    def install_program(self, does: str, *options: str) -> subprocess.CompletedProcess[str]:
        """The same for a program that `does` this."""
        script(self.release / "tarab-gui", does)
        env = {"HOME": str(self.home), "PATH": f"{self.programs}{os.pathsep}{REAL_PATH}"}
        command = ["sh", str(self.release / "install.sh"), *options]
        return subprocess.run(command, env=env, capture_output=True, text=True, check=False)

    def version(self) -> str:
        """That of the installed GUI."""
        return subprocess.run([self.gui, "--version"], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def computer(tmp_path: Path) -> Computer:
    """Nothing is missing, and no GUI is open."""
    made = Computer(tmp_path / "release", tmp_path / "bin", tmp_path / "home")
    shutil.copytree(GUI / "assets", made.release / "assets")
    shutil.copy(GUI / "install.sh", made.release)
    script(made.programs / "ldconfig", "echo 'libxkbcommon-x11.so.0 => /usr/lib/libxkbcommon-x11.so.0'")
    script(made.programs / "pgrep", "exit 1")
    script(made.programs / "tarab", "echo tarab 0.2.0")
    return made


@pytest.mark.parametrize(
    ("ldconfig", "warned"),
    [
        ("echo '\tlibxkbcommon-x11.so.0 (libc6,x86-64) => /usr/lib/libxkbcommon-x11.so.0'", False),
        ("echo '\tlibxkbcommon.so.0 (libc6,x86-64) => /usr/lib/libxkbcommon.so.0'", True),
        ("exit 1", False),
    ],
    ids=["there", "missing", "not known"],
)
def test_a_missing_library_is_named_and_the_gui_is_installed(
    computer: Computer, ldconfig: str, warned: bool
) -> None:
    script(computer.programs / "ldconfig", ldconfig)
    done = computer.install("0.2.0")
    assert (done.returncode, computer.version()) == (0, "tarab-gui 0.2.0\n")
    assert "Installed tarab-gui 0.2.0." in done.stdout
    assert ("libxkbcommon-x11 is not installed" in done.stderr) is warned
    assert ("libxkbcommon-x11-0 on Debian" in done.stderr) is warned


@pytest.mark.parametrize(
    ("before", "said"),
    [
        ("echo tarab-gui 0.1.9", "Updated tarab-gui 0.1.9 to 0.1.10."),
        ("echo Usage >&2; exit 2", "Updated tarab-gui 0.1.0 to 0.1.10."),
        ("echo tarab-gui 0.1.10", "Installed tarab-gui 0.1.10 again."),
    ],
    ids=["older", "the first release, which does not say its version", "the same"],
)
def test_it_says_which_version_it_replaces(computer: Computer, before: str, said: str) -> None:
    script(computer.gui, before)
    done = computer.install("0.1.10")
    assert said in done.stdout
    assert computer.version() == "tarab-gui 0.1.10\n"


def test_an_older_version_is_installed_only_when_asked_for(computer: Computer) -> None:
    computer.install("0.2.0")
    refused = computer.install("0.1.9")
    assert refused.returncode == 1
    assert "tarab-gui 0.2.0 is installed, and this one is older: 0.1.9." in refused.stderr
    assert "./install.sh --older" in refused.stderr
    assert computer.version() == "tarab-gui 0.2.0\n"
    assert computer.install("0.1.9", "--older").returncode == 0
    assert computer.version() == "tarab-gui 0.1.9\n"


def test_a_program_that_does_not_run_here_replaces_nothing(computer: Computer) -> None:
    computer.install("0.1.9")
    done = computer.install_program("echo no such glibc >&2; exit 1")
    assert done.returncode == 1 and "no such glibc" in done.stderr and "does not run" in done.stderr
    assert computer.version() == "tarab-gui 0.1.9\n"


def test_a_gui_that_is_open_goes_on_and_the_user_is_told(computer: Computer) -> None:
    """A program that is written to while it runs crashes, so the new one is another file."""
    computer.install("0.1.9")
    script(computer.programs / "pgrep", "echo 1234")
    with computer.gui.open() as running:
        done = computer.install("0.2.0")
        assert "0.1.9" in running.read()
    assert "still the version before" in done.stdout
    assert [file.name for file in computer.gui.parent.iterdir()] == ["tarab-gui"]


@pytest.mark.parametrize(
    ("tarab", "said"),
    [
        ("echo tarab 0.2.0", ""),
        ("echo tarab 0.1.0", "is 0.1.0, and this GUI is 0.2.0"),
        ("exit 127", "does not run"),
    ],
)
def test_a_tarab_of_another_version_is_named(computer: Computer, tarab: str, said: str) -> None:
    script(computer.programs / "tarab", tarab)
    done = computer.install("0.2.0")
    assert done.returncode == 0
    assert said in done.stderr
    assert ("uv tool install --force ./musicctl-0.2.0-py3-none-any.whl" in done.stderr) is bool(said)


def test_the_gui_of_musicctl_goes_on_under_its_name_and_is_in_the_menu_once(computer: Computer) -> None:
    """Shortcuts of the user still start it. An update of 0.4.2 asks the program of that name for its version."""
    before, share = computer.gui.with_name("musicctl-gui"), computer.home / ".local/share"
    script(before, "echo musicctl-gui 0.4.2")
    old = [
        share / "applications/musicctl-gui.desktop",
        share / "icons/hicolor/scalable/apps/musicctl-gui.svg",
    ]
    for path in old:
        path.parent.mkdir(parents=True)
        path.touch()
    refused = computer.install("0.1.9")
    assert refused.returncode == 1 and "tarab-gui 0.4.2 is installed" in refused.stderr
    assert "Updated tarab-gui 0.4.2 to 0.5.0." in computer.install("0.5.0").stdout
    assert before.resolve() == computer.gui and computer.version() == "tarab-gui 0.5.0\n"
    assert not any(path.exists() for path in old)
    assert (share / "applications/tarab-gui.desktop").is_file()


def test_the_icon_is_there_in_each_size_that_it_says(computer: Computer) -> None:
    computer.install("0.5.0")
    icons = computer.home / ".local/share/icons/hicolor"
    assert (icons / "scalable/apps/tarab-gui.svg").is_file()
    sizes = {path.parent.parent.name: path.read_bytes()[16:24] for path in icons.glob("*/apps/*.png")}
    sides = [16, 22, 24, 32, 48, 64, 96, 128, 256, 512]
    assert sizes == {f"{side}x{side}": side.to_bytes(4) * 2 for side in sides}


def test_a_new_user_gets_only_the_new_name(computer: Computer) -> None:
    computer.install("0.5.0")
    assert [file.name for file in computer.gui.parent.iterdir()] == ["tarab-gui"]

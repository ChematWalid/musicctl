"""`gui/install.sh`: what it installs, and what it says when a library of X11 is missing."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.conftest import REAL_PATH, executable, on_linux

GUI = Path(__file__).parent.parent / "gui"


@on_linux("Windows has an installer")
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
    tmp_path: Path, ldconfig: str, warned: bool
) -> None:
    release, programs, home = tmp_path / "release", tmp_path / "bin", tmp_path / "home"
    shutil.copytree(GUI / "assets", release / "assets")
    shutil.copy(GUI / "install.sh", release)
    (release / "musicctl-gui").write_text("the program")
    programs.mkdir()
    (programs / "ldconfig").write_text(f"#!/bin/sh\n{ldconfig}\n")
    executable(programs / "ldconfig")
    env = {"HOME": str(home), "PATH": f"{programs}{os.pathsep}{REAL_PATH}"}
    done = subprocess.run(
        ["sh", str(release / "install.sh")], env=env, capture_output=True, text=True, check=True
    )
    assert (home / ".local/bin/musicctl-gui").read_text() == "the program"
    assert "Installed musicctl-gui" in done.stdout
    assert ("libxkbcommon-x11 is not installed" in done.stderr) is warned
    assert ("libxkbcommon-x11-0 on Debian" in done.stderr) is warned

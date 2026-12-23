"""A program is updated by what installed it."""

from __future__ import annotations

from pathlib import Path

import pytest

from musicctl.platform.posix.programs import UPDATERS as POSIX
from musicctl.platform.windows.programs import UPDATERS as WINDOWS
from musicctl.services import updating
from musicctl.services.setup import PROGRAMS
from musicctl.services.updating import update_command

PACKAGES = PROGRAMS["yt-dlp"].packages


@pytest.fixture
def there(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """The package managers of the computer, which is a Linux."""
    found = {"pacman", "apt"}
    monkeypatch.setattr("shutil.which", lambda name, path=None: name if name in found else None)
    monkeypatch.setattr(updating, "UPDATERS", POSIX)
    return found


@pytest.mark.parametrize(
    ("folder", "command"),
    [
        ("uv/tools/yt-dlp/bin", "uv tool upgrade yt-dlp"),
        ("uv/tools/spotdl/bin", "uv tool upgrade spotdl"),
        ("pipx/venvs/yt-dlp/bin", "pipx upgrade yt-dlp"),
        ("bin", ""),
    ],
)
def test_the_folder_tells_who_installed_it(
    tmp_path: Path, there: set[str], folder: str, command: str
) -> None:
    program = tmp_path / folder / "yt-dlp"
    program.parent.mkdir(parents=True)
    program.write_text("#!/usr/bin/env python3\n")
    assert update_command(str(program), PACKAGES) == command


def test_a_small_starter_tells_it_by_its_python(
    tmp_path: Path, there: set[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "yt-dlp.exe"
    program.write_bytes(b"MZ")
    python = "/home/me/AppData/Roaming/uv/tools/yt-dlp/Scripts/python.exe"
    monkeypatch.setattr(updating, "interpreter", lambda path: python)
    assert update_command(str(program), PACKAGES) == "uv tool upgrade yt-dlp"
    monkeypatch.setattr(updating, "LARGEST_STARTER", 1)
    assert update_command(str(program), PACKAGES) == ""


def test_the_package_manager_that_is_there_updates_its_own(
    tmp_path: Path, there: set[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    system = tmp_path / "usr/bin/yt-dlp"
    assert update_command(str(system), PACKAGES) == "sudo pacman -Syu yt-dlp"
    there.remove("pacman")
    assert update_command(str(system), PACKAGES) == "", "apt has only old ones"
    monkeypatch.setattr(updating, "UPDATERS", WINDOWS)
    there.add("winget")
    links = tmp_path / "Microsoft/WinGet/Links/yt-dlp.exe"
    assert update_command(str(links), PACKAGES) == "winget upgrade --id yt-dlp.yt-dlp"

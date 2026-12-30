"""What builds a release, and what `tarab update` looks for in one, have the same names."""

from __future__ import annotations

import platform
import re
import sys
from fnmatch import fnmatch
from pathlib import Path

from tarab.platform.posix.release import GUI_ARCHIVE
from tarab.platform.windows.release import SETUP
from tarab.updates.files import SUMS
from tarab.updates.source import REPOSITORY
from tarab.updates.with_uv import WHEEL as WHEELS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))

import releases  # noqa: E402

ARCHIVE = GUI_ARCHIVE.replace(platform.machine(), "x86_64")
"""That of the release, which is built on such a machine."""
WHEEL = WHEELS.format("musicctl", "{}")
"""uv and pip know the package by its former name."""
RELEASE = ".github/workflows/release.yml"


def text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def found(pattern: str, name: str) -> str:
    """The first group of the only place in the file `name` that is like `pattern`."""
    [place] = re.findall(pattern, text(name), re.MULTILINE)
    return str(place)


def test_the_stand_in_has_the_files_that_an_update_looks_for() -> None:
    now = {SETUP, ARCHIVE, WHEELS.format("tarab", "{}")}
    before = {name.replace("tarab", "musicctl") for name in now}
    assert set(releases.FILES) == now | before
    assert (releases.SUMS, releases.REPOSITORY) == (SUMS, REPOSITORY)


def test_the_installer_is_built_under_its_name() -> None:
    of_inno_setup = found(r"^OutputBaseFilename=(.+)$", "packaging/windows/tarab.iss") + ".exe"
    assert of_inno_setup.replace("{#Version}", "{}") == SETUP
    of_the_build = found(r'^Get-Item "dist/(.+)"$', "packaging/windows/build.ps1")
    assert of_the_build.replace("$version", "{}") == SETUP
    uploaded = found(r"path: dist/(.+)$", ".github/workflows/windows-installer.yml")
    assert fnmatch(SETUP, uploaded)


def test_updates_of_musicctl_find_their_files_too() -> None:
    """Version 0.4.2 and those before it look for the installer and the GUI under the former name."""
    assert 'cp "$setup" "${setup/tarab-/musicctl-}"' in text(RELEASE)
    assert 'for name in "tarab-$of_this" "musicctl-$of_this"; do' in text("gui/archive.sh")
    assert 'ln -s tarab-gui "$stage/musicctl-gui"' in text("gui/archive.sh")
    for program in ("tarab.exe", "musicctl.exe"):
        assert f'Invoke-Checked "$folder/{program}" --version' in text("packaging/windows/build.ps1")


def test_the_archive_of_the_gui_is_built_under_its_name() -> None:
    name = "tarab-" + found(r"^of_this=(.+)$", "gui/archive.sh")
    known = {"$(cargo pkgid | sed 's/.*[#@]//')": "{}", "$(uname -m)": "x86_64"}
    for asked, answer in known.items():
        assert asked in name
        name = name.replace(asked, answer)
    assert f"{name}.tar.gz" == ARCHIVE
    assert found(r'-czf "\.\./dist/(\S+)" "\$name"$', "gui/archive.sh") == "$name.tar.gz"
    assert found(r"^exec \./(\S+) ", "gui/package.sh") == "archive.sh"


def test_the_wheel_has_the_name_that_python_gives_it() -> None:
    project = found(r'^name = "(.+)"$', "pyproject.toml")
    assert f"{project}-{{}}-py3-none-any.whl" == WHEEL


def test_each_file_of_a_release_has_a_checksum_and_the_tag_of_its_version() -> None:
    summed, into = re.findall(r"sha256sum (.+) \| tee (\S+)$", text(RELEASE), re.MULTILINE)[0]
    assert into == SUMS
    for name in releases.FILES:
        assert any(fnmatch(name, pattern) for pattern in summed.split()), name
    assert '"$GITHUB_REF_NAME" != "v$version"' in text(RELEASE)
    assert 'gh release create "$GITHUB_REF_NAME" dist/*' in text(RELEASE)

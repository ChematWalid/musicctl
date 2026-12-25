"""What builds a release, and what `musicctl update` looks for in one, have the same names."""

from __future__ import annotations

import platform
import re
import sys
from fnmatch import fnmatch
from pathlib import Path

from musicctl.platform.posix.release import GUI_ARCHIVE
from musicctl.platform.windows.release import SETUP
from musicctl.updates.files import SUMS
from musicctl.updates.source import REPOSITORY
from musicctl.updates.with_uv import WHEEL

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))

import releases  # noqa: E402

ARCHIVE = GUI_ARCHIVE.replace(platform.machine(), "x86_64")
"""That of the release, which is built on such a machine."""
RELEASE = ".github/workflows/release.yml"


def text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def found(pattern: str, name: str) -> str:
    """The first group of the only place in the file `name` that is like `pattern`."""
    [place] = re.findall(pattern, text(name), re.MULTILINE)
    return str(place)


def test_the_stand_in_has_the_files_that_an_update_looks_for() -> None:
    assert set(releases.FILES) == {SETUP, WHEEL, ARCHIVE}
    assert (releases.SUMS, releases.REPOSITORY) == (SUMS, REPOSITORY)


def test_the_installer_is_built_under_its_name() -> None:
    of_inno_setup = found(r"^OutputBaseFilename=(.+)$", "packaging/windows/musicctl.iss") + ".exe"
    assert of_inno_setup.replace("{#Version}", "{}") == SETUP
    of_the_build = found(r'^Get-Item "dist/(.+)"$', "packaging/windows/build.ps1")
    assert of_the_build.replace("$version", "{}") == SETUP
    uploaded = found(r"path: dist/(.+)$", ".github/workflows/windows-installer.yml")
    assert fnmatch(SETUP, uploaded)


def test_the_archive_of_the_gui_is_built_under_its_name() -> None:
    name = found(r"^name=(.+)$", "gui/archive.sh")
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

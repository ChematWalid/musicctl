"""No theme is lost: by a restore, or by two changes at the same time."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_themes import Run, theme
from tests.test_themes import place as place
from tests.test_themes import run as run

NEWER = b"corners = 'of a later version'  # mine"


@pytest.fixture
def archive(run: Run, place: Path, tmp_path: Path) -> Path:
    """A backup with the theme Night."""
    run("theme", "save", "Night", "--from", "Black", "--set", "corners=1")
    file = tmp_path / "b.zip"
    run("backup", "-o", str(file))
    return file


@pytest.mark.parametrize("data", [NEWER, b"\xff\xfe", b"#" * 70_000], ids=["newer", "no text", "large"])
def test_a_restore_sets_a_theme_aside_that_cannot_be_read(
    run: Run, place: Path, archive: Path, data: bytes
) -> None:
    for name in ("Night.toml.unreadable", "Night.toml.unreadable-2"):
        (place / "Night.toml").write_bytes(data)
        assert run("restore", str(archive))["themes"] == ["Night"]
        assert theme(run, "Night")["values"]["corners"] == 1
        assert (place / name).read_bytes() == data


@pytest.mark.parametrize("data", [NEWER, b"corners = 5", None], ids=["newer", "readable", "gone"])
def test_a_theme_that_is_a_link_stays_one(
    run: Run, place: Path, archive: Path, tmp_path: Path, data: bytes | None
) -> None:
    target = tmp_path / "dotfiles" / "night.toml"
    target.parent.mkdir()
    if data is not None:
        target.write_bytes(data)
    (place / "Night.toml").unlink()
    try:
        (place / "Night.toml").symlink_to(target)
    except OSError:
        pytest.skip("this user may make no links")
    run("restore", str(archive))
    assert (place / "Night.toml").is_symlink() and b"corners = 1" in target.read_bytes()
    aside = target.with_name("night.toml.unreadable")
    assert (aside.read_bytes() if aside.exists() else None) == (NEWER if data == NEWER else None)

"""No theme is lost: by a restore, or by two changes at the same time."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

import pytest

from musicctl.core.config import MusicConfig
from musicctl.core.lock import library_lock
from musicctl.themes import changes
from tests.test_backup import rebuild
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


@pytest.fixture
def meanwhile(run: Run, monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """The command that is given here has the themes first: it is run while the next one waits for them."""
    waiting: list[tuple[str, ...]] = []

    def lock(*args: Any, **kwargs: Any) -> AbstractContextManager[Path]:
        if waiting:
            run(*waiting.pop())
        return library_lock(*args, **kwargs)

    monkeypatch.setattr(changes, "library_lock", lock)
    return lambda *args: waiting.append(args)


def test_a_name_is_taken_by_the_first_of_two(
    run: Run, place: Path, tmp_path: Path, meanwhile: Callable[..., None]
) -> None:
    run("theme", "save", "Other", "--from", "Black")
    run("theme", "export", "Other", "-o", str(tmp_path / "Other.toml"))
    for number, args in enumerate(
        (
            ("save", "{}", "--from", "Paper"),
            ("rename", "Other", "{}"),
            ("import", str(tmp_path / "Other.toml"), "--name", "{}"),
        )
    ):
        name = f"Same {number}"
        meanwhile("theme", "save", name, "--from", "Black", "--set", "corners=7")
        assert "already" in run("theme", *(arg.format(name) for arg in args), code=2)
        assert theme(run, name)["values"]["corners"] == 7
    assert (place / "Other.toml").is_file()


def test_the_colours_of_both_are_kept(run: Run, meanwhile: Callable[..., None]) -> None:
    meanwhile("theme", "use", "Black", "--keep-colours")
    run("theme", "use", "Paper", "--keep-colours")
    assert theme(run, "Black")["keeps"] and theme(run, "Paper")["keeps"]


def test_two_values_of_one_theme_are_both_saved(run: Run, meanwhile: Callable[..., None]) -> None:
    run("theme", "save", "Night", "--from", "Black")
    meanwhile("theme", "save", "Night", "--set", "corners=1")
    run("theme", "save", "Night", "--set", "row_height=33")
    values = theme(run, "Night")["values"]
    assert (values["corners"], values["row_height"]) == (1, 33)


def test_a_theme_that_was_turned_on_meanwhile_is_off_when_it_is_deleted(
    run: Run, meanwhile: Callable[..., None]
) -> None:
    run("theme", "save", "Night", "--from", "Black")
    meanwhile("theme", "use", "Night")
    run("theme", "delete", "Night")
    assert run("theme", "list")["look"]["problem"] == ""


def test_undo_takes_back_what_was_last(run: Run, meanwhile: Callable[..., None]) -> None:
    run("theme", "save", "Night", "--from", "Black")
    meanwhile("theme", "save", "Evening", "--from", "Black")
    run("undo", "--theme")
    names = {it["name"] for it in run("theme", "list")["themes"]}
    assert "Night" in names and "Evening" not in names


def test_a_restore_waits_for_a_change_of_the_themes(run: Run, cfg: MusicConfig, archive: Path) -> None:
    with library_lock(cfg.state_dir, filename=changes.LOCK):
        assert "already running" in run("--lock-timeout", "0", "restore", str(archive), code=3)


@pytest.mark.parametrize("data", [NEWER, b"\xff\xfe", b"[broken", b"#" * 70_000])
def test_a_theme_that_cannot_be_read_does_not_stop_a_restore(run: Run, archive: Path, data: bytes) -> None:
    rebuild(archive, lambda members: members.update({"themes/Newer.toml": data}))
    run("theme", "delete", "Night")
    planned = run("-n", "restore", str(archive))
    done = run("restore", str(archive))
    for report in (planned, done):
        assert report["themes"] == ["Night"]
        [left_out] = report["themes_not_used"]
        assert left_out.startswith("Newer: ")
    names = {it["name"] for it in run("theme", "list")["themes"]}
    assert "Night" in names and "Newer" not in names

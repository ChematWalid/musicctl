"""Updates to and from the former name: of the package that uv knows, of the command and of the GUI."""

from __future__ import annotations

import pytest

from tarab.updates import idle, with_uv
from tests.updates.conftest import Ask
from tests.updates.releases import GUI, NEW, WHEEL, Computer, GitHub, packed, script

TARAB = WHEEL.replace("musicctl", "tarab")


def test_a_later_release_can_call_its_package_tarab(update: Ask, computer: Computer, github: GitHub) -> None:
    github.files[TARAB] = github.files.pop(WHEEL)
    assert update("install")["ok"] and computer.versions == (NEW, NEW) and computer.left_over == []
    assert computer.uv_was_told[-1].startswith("tarab @ ") and computer.uv_was_told[-1].endswith(TARAB)
    assert (computer.links / "tarab").resolve() == computer.environment / "bin/tarab"
    assert with_uv.receipt().itself["name"] == "tarab" and with_uv.lasting_problem() == ""


def test_its_package_goes_away_again_after_an_error(update: Ask, computer: Computer, github: GitHub) -> None:
    github.files |= {TARAB: github.files.pop(WHEEL), f"{GUI}.tar.gz": packed("exit 1")}
    assert not update("install")["ok"] and computer.versions == ("old", "old")
    assert with_uv.receipt().itself["name"] == "musicctl" and computer.left_over == []


def test_a_release_with_both_packages_brings_the_one_of_tarab(
    update: Ask, computer: Computer, github: GitHub
) -> None:
    github.files[TARAB] = github.files[WHEEL]
    assert update("install")["ok"] and TARAB in github.names and WHEEL not in github.names


def test_the_gui_of_musicctl_is_updated_too(update: Ask, computer: Computer) -> None:
    before = computer.links / "musicctl-gui"
    computer.gui.rename(before)
    script(before, "#!/bin/sh\necho musicctl-gui old\n")
    assert update("install")["ok"] and computer.versions == (NEW, NEW)


@pytest.mark.parametrize("command", ["tarab", "musicctl"])
def test_either_command_shows_where_the_commands_are(update: Ask, computer: Computer, command: str) -> None:
    receipt = computer.environment / "uv-receipt.toml"
    receipt.write_text(receipt.read_text().replace('name = "tarab"', f'name = "{command}"'))
    assert update("install")["ok"] and computer.versions == (NEW, NEW)


@pytest.mark.parametrize("name", ["tarab-gui", "musicctl-gui"])
def test_a_gui_that_was_opened_under_either_name_is_open(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setattr(idle, "running", lambda program: [1] if program.removesuffix(".exe") == name else [])
    assert idle.gui_is_open()

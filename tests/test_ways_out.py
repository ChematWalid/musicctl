"""What an error leads to: the setting that is wrong, the folder of a file, the rules."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.errors import MusicctlError
from musicctl.ops import config_file
from musicctl.services import timers

type Run = Callable[..., dict[str, Any]]

RULES = """
[smart."Good"]
artist = "Alpha"
[smart."Wrong"]
sort = "x"
"""


@pytest.fixture
def run(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command with `more` in the config file; returns its JSON."""
    config = sandbox / "config.toml"
    usual = config.read_text(encoding="utf-8")

    def call(more: str, *args: str) -> dict[str, Any]:
        config.write_text(usual + more, encoding="utf-8")
        capsys.readouterr()
        main(["-c", str(config), "--json", *args])
        answer: dict[str, Any] = json.loads(capsys.readouterr().out)
        return answer

    return call


@pytest.mark.parametrize(
    ("more", "command", "setting"),
    [
        ("[recommend]\ndaily_keep = 99", ("recommend", "days"), "recommend.daily_keep"),
        ("[recommend]\ndaily_from = 5", ("recommend", "days"), "recommend.daily_from"),
        ('[phone]\nreach = "all"', ("phone", "status"), "phone.reach"),
        ("[phone]\nport = 7", ("phone", "status"), "phone.port"),
    ],
)
def test_a_wrong_setting_is_named(run: Run, more: str, command: tuple[str, str], setting: str) -> None:
    error = run(more, *command)["error"]
    assert (error["action"], error["setting"]) == ("edit_settings", setting)
    assert setting in error["message"]
    assert run(more, "config", "options")["ok"], "the settings open all the same"


def test_a_wrong_setting_is_named_before_the_system_is_asked(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise MusicctlError("The system does not say what runs.")

    monkeypatch.setattr(timers, "status", refuse)
    assert run("[phone]\nport = 7", "phone", "status")["error"]["setting"] == "phone.port"


def test_a_file_that_cannot_be_written_leads_to_its_folder(
    run: Run, sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(config_file, "atomic_write_text", refuse)
    error = run("", "config", "set", "recommend.daily_keep", "3")["error"]
    assert (error["action"], error["folder"]) == ("", str(sandbox))


def test_one_wrong_rule_does_not_hide_the_others(run: Run, cfg: MusicConfig) -> None:
    listed = run(RULES, "smart", "list")
    assert listed["ok"] and [rule["name"] for rule in listed["data"]] == ["Good"]
    [warning] = listed["meta"]["warnings"]
    assert "Wrong" in warning and "sort must be" in warning and "left out" in warning
    assert [filled["name"] for filled in run(RULES, "smart", "refresh")["data"]] == ["Good"]
    assert (cfg.playlists_dir / "Good.m3u8").is_file() and not (cfg.playlists_dir / "Wrong.m3u8").exists()


def test_a_wrong_rule_is_still_refused_when_it_is_written(run: Run) -> None:
    assert not run("", "smart", "save", "Bad", "--rule", '{"sort": "x"}')["ok"]


def test_a_rule_without_its_playlist_leads_to_the_rules(run: Run) -> None:
    rule = '\n[smart."Mix"]\nsource = ["Gone"]\n'
    assert run(rule, "smart", "refresh")["error"]["action"] == "edit_rules"
    assert run(rule, "smart", "list")["ok"], "the rule can be changed there"

"""Every command has a place in the window. One that is new here must get one, or a reason why not."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Collection
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.commands import COMMANDS
from musicctl.core.config import MusicConfig
from musicctl.platform.players import NOT_HERE
from musicctl.settings import sinks

WINDOW = Path(__file__).parent.parent / "gui" / "src"

TERMINAL_ONLY = {
    "browse": "it needs fzf, and the window has a search of its own",
    "completion": "it is for shells",
    "serve": "the window starts it itself",
    "lyrics live": "it is for terminals and status bars",
    "lyrics plugin": "it is for terminals",
    "config init": "the first setting that the window saves makes the file",
    "config edit": "it opens an editor in the terminal",
    "player toggle": "its button knows which of `pause` and `resume` it is",
    "phone password": "the server has a method for it, so that the password comes in no log",
    "update now": "the GUI looks, shows what is new and asks by itself, and then runs `update install`",
    "config migrate": "it is for the files of an older program",
}
"""Commands, and actions of commands, that the window leaves out on purpose."""

ACTION = r'args!\[\s*"([a-z]+)",\s*"([a-z-]+)"'
"""A command with its action, which says nothing about another command with an action of that name."""

OTHERWISE = {
    "refresh": 'args!["players", "sync"]',
    "watch": '"watch"]',
    "like": '"like"',
    "unlike": '"unlike"',
}
"""
What the window does instead of a command, or how it names it.

`watch` is a service there (`timer enable watch`), and the heart shows whether it is `like` or `unlike`.
"""


def _source() -> str:
    """The window without comments and tests. Names of toasts look like commands."""
    files = [p for p in sorted(WINDOW.rglob("*.rs")) if p.name != "tests.rs" and "tests" not in p.parts]
    texts = (re.split(r"^#\[cfg\(test\)\]\nmod tests \{", p.read_text(), flags=re.M)[0] for p in files)
    text = re.sub(r"^\s*//.*$", "", "\n".join(texts), flags=re.M)
    return re.sub(r'\.key\("[a-z]+"\)', "", text)


def _actions(name: str) -> list[str]:
    """What the first argument of a command can be, if that is one of a few words."""
    parser = argparse.ArgumentParser()
    COMMANDS.get(name).configure(parser)
    first = next((a for a in parser._actions if not a.option_strings), None)
    return [str(choice) for choice in (first.choices if first and first.choices else [])]


def _missing(source: str) -> set[str]:
    """The commands and actions that the window never asks for."""
    called = set(re.findall(r'args!\[\s*"([a-z]+)"', source))
    asked = set(re.findall(ACTION, source))
    words = set(re.findall(r'"([a-z]+)"', re.sub(ACTION, "", source)))
    missing = set()
    for name in COMMANDS.names():
        if name in called or (name in OTHERWISE and OTHERWISE[name] in source):
            missing |= {
                f"{name} {action}"
                for action in _actions(name)
                if (name, action) not in asked and action not in words
            }
        else:
            missing.add(name)
    return missing


def test_every_command_is_in_the_window() -> None:
    assert _missing(_source()) == set(TERMINAL_ONLY)


def test_what_was_missing_once_stays_there() -> None:
    """The gaps of issue #145 were options, which the comparison above does not see."""
    source = _source()
    wanted = ['"--list"', '"--to={}"', '"--dry-run"', '"--privacy={privacy}"', '"--prune-orphans"']
    assert [text for text in wanted if text not in source] == []


type Form = dict[str, tuple[str, frozenset[str]]]
"""The settings by key, each with its type and the names of its fields."""


def _form(options: dict[str, Any]) -> Form:
    return {it["key"]: (it["type"], frozenset(it)) for it in options["settings"]}


def _of_players(form: Form, players: Collection[str]) -> set[str]:
    return {key for key in form if key.startswith(tuple(f"sinks.{player}." for player in players))}


@pytest.mark.parametrize("not_here", [NOT_HERE, ("cliamp",)], ids=["this system", "as on Windows"])
def test_the_window_is_tested_with_the_settings_that_there_are(
    cfg: MusicConfig,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    not_here: tuple[str, ...],
) -> None:
    """
    After a change of the settings: `musicctl --json config options`, its `data` in an empty home on Linux.

    Only settings of players that this system does not have may be missing here.
    """
    monkeypatch.setattr(sinks, "NOT_HERE", not_here)
    assert main(["-c", str(cfg.path), "--json", "config", "options"]) == 0
    now = json.loads(capsys.readouterr().out)["data"]
    data = json.loads((WINDOW / "app" / "tests" / "options.json").read_text(encoding="utf-8"))
    tested = _form(data)
    elsewhere = _of_players(tested, not_here)
    assert {key: form for key, form in tested.items() if key not in elsewhere} == _form(now)
    assert data["lists"].keys() == now["lists"].keys()
    assert [(row["key"], set(row)) for row in data["secrets"]] == [
        (row["key"], set(row)) for row in now["secrets"]
    ]


def test_a_new_command_is_noticed() -> None:
    source = _source()
    assert "backup" in _missing(source.replace('"backup"', '"other"'))
    assert "timer enable" in _missing(source.replace('"enable"', '"other"'))

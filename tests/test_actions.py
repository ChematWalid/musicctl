"""Texts name no command: what helps is an action beside them, with a button in the window."""

from __future__ import annotations

import ast
import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from musicctl.actions import ACTIONS, Action, with_command
from musicctl.cli import build_parser, main
from musicctl.commands import COMMANDS
from musicctl.core.messages import TerminalFormatter, action_of
from musicctl.errors import MusicctlError

PACKAGE = Path(__file__).parent.parent / "musicctl"
COMMAND = re.compile(rf"(?<!a )musicctl (-|({'|'.join(COMMANDS.names())})\b)")
LOGS = ("debug", "info", "warning", "error", "exception")
VALUES = {"PLAYLIST": "Mix", "FOLDER": "/music", "FILE": "a.zip", "URL": "https://youtu.be/x"}


def _tells(node: ast.AST) -> bool:
    """Whether what is in `node` is told to the user: an error that is raised, or a line of the log."""
    call = node.func if isinstance(node, ast.Call) else None
    return isinstance(node, ast.Raise) or (
        isinstance(call, ast.Attribute) and call.attr in LOGS and ast.unparse(call.value) == "log"
    )


def named_commands(source: str) -> Iterator[str]:
    """The told texts with a command in them. How a command itself is to be used is no advice."""
    for told in filter(_tells, ast.walk(ast.parse(source))):
        for node in ast.walk(told):
            text = node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""
            if COMMAND.search(text) and not text.startswith("Usage: "):
                yield text


def test_no_error_sends_people_to_a_terminal() -> None:
    found = {
        f"{path.relative_to(PACKAGE)}: {text}"
        for path in PACKAGE.rglob("*.py")
        for text in named_commands(path.read_text(encoding="utf-8"))
    }
    assert found == set(), "Give the error an `action` (musicctl/actions.py) instead."


def test_a_command_in_a_text_is_noticed() -> None:
    assert list(named_commands("raise MusicctlError(f'{x} fails: run `musicctl auth ytmusic`')"))
    assert list(named_commands("log.warning('Run `musicctl -n sync`')"))
    assert not list(named_commands("raise UsageError('Usage: musicctl smart save NAME')"))
    assert not list(named_commands("raise UsageError('Another musicctl changes the library.')"))


@pytest.mark.parametrize("action", ACTIONS)
def test_every_action_is_a_command_that_there_is(action: Action) -> None:
    words = [VALUES.get(word, word) for word in ACTIONS[action].split()]
    assert words[0] == "musicctl"
    build_parser().parse_args(words[1:])


def test_every_action_is_in_the_guide() -> None:
    guide = (PACKAGE.parent / "docs" / "GUIDE.md").read_text(encoding="utf-8")
    table = guide.partition("### What a message leads to, for programs")[2].partition("\n### ")[0]
    assert {name for name in ACTIONS if f"`{name}`" not in table} == set()


def test_an_error_carries_its_action_to_both(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = str(tmp_path / "none.toml")
    assert main(["-c", config, "list"]) == 2
    shown = capsys.readouterr().err
    assert shown.splitlines()[0].endswith("none.toml.") and shown.splitlines()[1] == "  musicctl config init"
    assert main(["--json", "-c", config, "list"]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["action"] == "create_config" and "musicctl config" not in error["message"]


def test_a_line_of_the_log_has_the_action_of_the_error_that_it_tells() -> None:
    error = MusicctlError("No login.", action="login_lastfm")
    record = logging.LogRecord("musicctl", logging.WARNING, "", 0, "Not sent: %s", (error,), None)
    assert action_of(record) == "login_lastfm"
    assert TerminalFormatter("%(message)s").format(record) == "Not sent: No login.\n  musicctl auth lastfm"
    assert with_command("Fine.", "") == "Fine."

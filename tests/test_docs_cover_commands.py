"""SPEC.md describes every command and option, and the program says "songs"."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

from musicctl.commands import COMMANDS

SPEC = (Path(__file__).parent.parent / "SPEC.md").read_text(encoding="utf-8")


def _described(name: str) -> str:
    """The sections that have the command in their title or show how to call it."""
    sections = re.split(r"^(?=#### )", SPEC[SPEC.index("### Subcommands") :], flags=re.M)
    called = re.compile(rf"(?:musicctl |`){re.escape(name)}\b")
    return "\n".join(s for s in sections if called.search(s.partition("\n")[0]))


@pytest.mark.parametrize("name", COMMANDS.names())
def test_every_option_is_described(name: str) -> None:
    parser = argparse.ArgumentParser(add_help=False)
    COMMANDS.get(name).configure(parser)
    text = _described(name)
    assert text, f"{name} has no section"
    options = [a for a in parser._actions if a.option_strings and a.help != argparse.SUPPRESS]
    missing = [a.option_strings for a in options if not any(o in text for o in a.option_strings)]
    assert missing == []


@pytest.mark.parametrize("name", COMMANDS.names())
def test_the_help_says_songs(name: str) -> None:
    """The folder Tracks/, and the value `tracks` of --sort, keep their names."""
    spec = COMMANDS.get(name)
    parser = argparse.ArgumentParser(add_help=False)
    spec.configure(parser)
    texts = [spec.help, *(a.help or "" for a in parser._actions)]
    assert [t for t in texts if re.search(r"(?<!plays, )\btracks?\b(?!/)", t, flags=re.I)] == []

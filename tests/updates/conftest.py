"""A made-up GitHub, and a computer with a musicctl that is older than what it has."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.updates import idle
from tests.updates.releases import Computer, GitHub, serving

type Ask = Callable[..., dict[str, Any]]


@pytest.fixture(autouse=True)
def no_gui_is_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever runs the tests may have theirs open."""
    monkeypatch.setattr(idle, "running", lambda program: [])


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> Iterator[GitHub]:
    """Where musicctl asks for releases."""
    made = GitHub()
    with serving(made) as address:
        monkeypatch.setenv("MUSICCTL_RELEASES", address)
        yield made


@pytest.fixture
def computer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, github: GitHub) -> Computer:
    """musicctl and the GUI are `old`, from a release, with uv."""
    if sys.platform == "win32":
        pytest.skip("Windows has an installer")
    made = Computer(tmp_path)
    monkeypatch.setattr(sys, "prefix", str(made.environment))
    monkeypatch.setenv("PATH", str(made.programs))
    return made


@pytest.fixture
def update(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> Ask:
    """Runs `musicctl update` with these words, and returns its envelope."""

    def ask(*words: str) -> dict[str, Any]:
        capsys.readouterr()
        code = main(["-c", str(cfg.path), "--json", "update", *words])
        envelope: dict[str, Any] = json.loads(capsys.readouterr().out)
        assert envelope["ok"] is (code == 0)
        return envelope

    return ask

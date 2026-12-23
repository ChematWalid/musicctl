"""How musicctl starts itself again."""

from __future__ import annotations

import sys

import pytest

from musicctl.core.own import own_command


def test_the_packed_program_is_no_python(monkeypatch: pytest.MonkeyPatch) -> None:
    assert own_command() == [sys.executable, "-m", "musicctl"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert own_command() == [sys.executable]

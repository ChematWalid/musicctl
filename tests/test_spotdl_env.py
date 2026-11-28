"""Helper-script runner: JSON parsing and retry on transient failures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from musicctl.download import spotdl_env
from musicctl.errors import MusicctlError


@pytest.fixture(autouse=True)
def use_this_python(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(spotdl_env, "spotdl_python", lambda: sys.executable)
    monkeypatch.setattr(spotdl_env, "RETRY_DELAY_SECONDS", 0.0)


def test_returns_parsed_json(tmp_path: Path) -> None:
    script = tmp_path / "ok.py"
    script.write_text("import json, sys; print(json.dumps({'arg': sys.argv[1]}))")
    assert spotdl_env.run_json_helper(script, "x", what="ok") == {"arg": "x"}


def test_retries_once_after_garbage_output(tmp_path: Path) -> None:
    marker = tmp_path / "ran-once"
    script = tmp_path / "flaky.py"
    script.write_text(
        "import pathlib, sys\n"
        f"m = pathlib.Path({str(marker)!r})\n"
        "if m.exists():\n    print('[1, 2]')\nelse:\n    m.touch(); print('[{oops')\n"
    )
    assert spotdl_env.run_json_helper(script, what="flaky") == [1, 2]


def test_gives_up_with_the_last_error(tmp_path: Path) -> None:
    script = tmp_path / "bad.py"
    script.write_text("import sys; sys.exit('boom')")
    with pytest.raises(MusicctlError, match="boom"):
        spotdl_env.run_json_helper(script, what="bad")

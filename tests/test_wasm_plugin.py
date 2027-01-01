"""
The cliamp 3 Lyrics visualizer: the committed lyrics.wasm, run by Node against a stub of cliamp's host.

kitty flips the letters of each piece itself: the piece on the right is sung first.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tarab.lyrics.plugin import WASM_SOURCE
from tarab.ui.rtl import visual_line
from tests import HOME, REAL_HOME
from tests.test_cliamp_plugin import ACCENT, PARITY_LINES, TEXT

HARNESS = Path(__file__).parent / "wasm" / "harness.mjs"
NODE = (
    shutil.which("node")
    and subprocess.check_output(
        ["node", "-p", "process.execPath"], text=True, env=os.environ | {HOME: str(REAL_HOME)}
    ).strip()
)
"""The real binary: the shim of a version manager needs the PATH and HOME that the tests hide."""
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node")


def render(track: Path, position: float, **config: str) -> str:
    return subprocess.run(
        [NODE, str(HARNESS), str(WASM_SOURCE), str(position), str(track), json.dumps(config)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def visible(frame: str) -> list[str]:
    return [line.strip() for line in re.sub(r"\x1b\[[0-9;]*m", "", frame).splitlines() if line.strip()]


def test_module_carries_the_manifest_beside_it() -> None:
    assert WASM_SOURCE.read_bytes().endswith(
        b"\x06cliamp" + WASM_SOURCE.with_name("plugin.json").read_bytes()
    )


@pytest.mark.parametrize("mode", ["visual", "kitty"])
@pytest.mark.parametrize("text", PARITY_LINES)
def test_plugin_matches_live_view_glyph_for_glyph(tmp_path: Path, text: str, mode: str) -> None:
    (tmp_path / "S.lrc").write_text(f"[00:01.00]{text}\n[00:05.00]{text}\n", encoding="utf-8")
    current, following, _estimated = visible(render(tmp_path / "S.mp3", 2.0, rtl=mode))
    assert current == following == visual_line(text, mode)


def test_english_is_filled_from_the_left(tmp_path: Path) -> None:
    (tmp_path / "En.words.lrc").write_text("[00:03.00]<00:03.00>Second <00:04.00>line <00:05.00>here\n")
    assert f"{ACCENT}Second {ACCENT}li{TEXT}ne {TEXT}here" in render(tmp_path / "En.mp3", 4.5)


@pytest.mark.parametrize(
    ("mode", "current"),
    [
        ("visual", f"{TEXT}!ﻙﺎ{ACCENT}ﻌﻣ {ACCENT}ﻲﻠﻤﺗ"),
        ("kitty", f"{TEXT}!مع{ACCENT}اك {ACCENT}تملي"),
        ("false", f"{ACCENT}تملي {ACCENT}مع{TEXT}اك!"),
    ],
)
def test_arabic_fill_follows_the_terminal_mode(tmp_path: Path, mode: str, current: str) -> None:
    (tmp_path / "Ar.words.lrc").write_text("[00:01.00]<00:01.00>تملي <00:02.00>معاك!\n")
    assert current in render(tmp_path / "Ar.mp3", 2.49, rtl=mode)

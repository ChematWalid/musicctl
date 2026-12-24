"""The cliamp Lyrics visualizer, executed with LuaJIT against a stub of cliamp's plugin API."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.commands import lyrics as commands_lyrics
from musicctl.lyrics import plugin as plugin_mod

HARNESS = Path(__file__).parent / "lua" / "harness.lua"
LUA = shutil.which("luajit") or shutil.which("lua5.1")
pytestmark = pytest.mark.skipif(LUA is None, reason="needs luajit or lua5.1")
ACCENT, TEXT = "\x1b[38;5;183m", "\x1b[38;5;189m"
VISUAL = {"TERM": "xterm-256color"}
"""A terminal without bidi, like Alacritty."""
KITTY = {"TERM": "xterm-kitty"}


def render(tmp_path: Path, track: str, position: float) -> str:
    out = subprocess.run(
        [LUA, str(HARNESS), str(HARNESS.parent), str(position), str(tmp_path / track)],
        capture_output=True,
        text=True,
        check=True,
        env=os.environ | VISUAL,
    ).stdout
    return out


def visible(frame: str) -> list[str]:
    return [line.strip() for line in re.sub(r"\x1b\[[0-9;]*m", "", frame).splitlines() if line.strip()]


def test_word_timed_song_highlights_word_by_word(tmp_path: Path) -> None:
    (tmp_path / "Song.words.lrc").write_text(
        "[00:01.00]<00:01.00>First <00:01.50>line\n[00:03.00]<00:03.00>Second <00:04.00>line <00:05.00>here\n[00:07.00]<00:07.00>Third\n"
    )
    frame = render(tmp_path, "Song.mp3", 4.5)
    assert visible(frame) == ["First line", "Second line here", "Third"]
    current = next(line for line in frame.splitlines() if "Second" in line)
    assert f"{ACCENT}Second {ACCENT}li{TEXT}ne {TEXT}here" in current


def test_line_timed_song_falls_back_to_estimated_words(tmp_path: Path) -> None:
    (tmp_path / "Plain.lrc").write_text("[00:01.00]Only line timing here\n[00:05.00]Next one\n")
    lines = visible(render(tmp_path, "Plain.mp3", 3.0))
    assert lines == ["Only line timing here", "Next one", "(word timing estimated)"]


def test_no_lyrics_message(tmp_path: Path) -> None:
    assert visible(render(tmp_path, "Missing.mp3", 1.0)) == ["No synced lyrics — run: musicctl lyrics fix"]


@pytest.mark.parametrize(
    ("version", "source"),
    [
        ("v2.5.0", plugin_mod.LUA_SOURCE),
        ("v3.0.2", plugin_mod.WASM_SOURCE),
        ("v12.0.0", plugin_mod.WASM_SOURCE),
        ("dev", plugin_mod.WASM_SOURCE),
    ],
)
def test_plugin_install_copies_and_trusts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str, source: Path
) -> None:
    """Updating must work too."""
    monkeypatch.setenv("CLIAMP_CONFIG_DIR", str(tmp_path / "cliamp"))
    target = tmp_path / "cliamp" / "plugins" / f"lyrics{source.suffix}"
    target.parent.mkdir(parents=True)
    target.write_text("an older version")
    calls: list[list[str]] = []
    monkeypatch.setattr(plugin_mod.shutil, "which", lambda name: "/usr/bin/cliamp")
    monkeypatch.setattr(
        plugin_mod.subprocess,
        "run",
        lambda cmd, **kw: (
            calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, f"cliamp version {version}\n", "")
        ),
    )
    assert main(["lyrics", "plugin"]) == 0
    assert target.read_bytes() == source.read_bytes()
    assert calls == [
        ["/usr/bin/cliamp", "--version"],
        ["/usr/bin/cliamp", "plugins", "trust", "lyrics", "--yes"],
    ]


def test_plugin_install_needs_cliamp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIAMP_CONFIG_DIR", str(tmp_path / "cliamp"))
    monkeypatch.setattr(plugin_mod.shutil, "which", lambda name: None)
    assert main(["lyrics", "plugin"]) == 1
    assert not (tmp_path / "cliamp").exists()


def test_plugin_install_tells_kitty_users_what_to_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(commands_lyrics, "install_plugin", lambda: tmp_path / "lyrics.wasm")
    monkeypatch.setattr(commands_lyrics, "terminal_mode", lambda: "kitty")
    assert main(["lyrics", "plugin"]) == 0
    assert 'rtl = "kitty"' in capsys.readouterr().out


def test_arabic_is_shaped_right_to_left_and_filled_from_the_right(tmp_path: Path) -> None:
    """The glyphs are those of `musicctl.ui.rtl`. "معاك" fills from its right edge."""
    (tmp_path / "Ar.words.lrc").write_text(
        "[00:01.00]<00:01.00>تملي <00:02.00>معاك\n[00:04.00]<00:04.00>حبيبي <00:05.00>love <00:05.50>you\n"
    )
    frame = render(tmp_path, "Ar.mp3", 2.5)
    assert visible(frame) == ["ﻙﺎﻌﻣ ﻲﻠﻤﺗ", "love you ﻲﺒﻴﺒﺣ"]
    current = next(line for line in frame.splitlines() if "ﻲﻠﻤﺗ" in line)
    assert f"{TEXT}ﻙﺎﻌ{ACCENT}ﻣ {ACCENT}ﻲﻠﻤﺗ" in current


def test_plugin_mirrors_parentheses_like_python(tmp_path: Path) -> None:
    (tmp_path / "P.lrc").write_text("[00:01.00](حبيبي) تملي\n[00:02.00]قلبي ( معاك )\n[00:09.00]x\n")
    lines = visible(render(tmp_path, "P.mp3", 3.0))
    assert "ﻲﻠﻤﺗ (ﻲﺒﻴﺒﺣ)" in lines and "( ﻙﺎﻌﻣ ) ﻲﺒﻠﻗ" in lines


DUMP = Path(__file__).parent / "lua" / "dump.lua"
PARITY_LINES = [
    "مهما يطول النوى لا أنسى ذِكراها",
    "فا بيلوموني وأنا البريء",
    "أكتر شيء مخيف هو الخوف ذاته",
    "المارڤ يتشوكا كلامي",
    "10 Juillet شفتك مشيتي بلا ما نڭول",
    "Sombre est ma vie دالليل ١٢ قبل",
    "بعدك عم بتصدقي حالك لما تقولي آخر shot؟",
    "تحب تكاتف OG يدور فالحومةshit COC",
    "back-pack و ماريجوانا ma plume، و mes amis، رزقي،",
    "رضيت بالله ربا وبالإسلام دينا",
    "والله، يحرم النوم على عيني",
    "لحالي مش ب-cliqua",
    "(حبيبي) تملي",
    "(حبيبي معاك! يا-حبيبي 2024حبيبي مرحبا، حُبِّي؟ ...",
]
"""
Real lyric lines that once rendered differently in the plugin and in the Alt+y view.

They have vowel marks, a hamza (which never joins), Maghrebi letters, Arabic-Indic digits, a mixed word, an Arabic
comma, no ligature after a joining letter, a ligature before punctuation, Latin after a hyphen, mirrored brackets,
and punctuation and digits stuck to words.
"""


@pytest.mark.parametrize("text", PARITY_LINES)
def test_plugin_matches_live_view_glyph_for_glyph(tmp_path: Path, text: str) -> None:
    from musicctl.ui.rtl import visual_line

    (tmp_path / "S.lrc").write_text(f"[00:01.00]{text}\n", encoding="utf-8")
    for terminal, mode in ((VISUAL, "visual"), (KITTY, "kitty")):
        out = subprocess.run(
            [LUA, str(DUMP), str(plugin_mod.LUA_SOURCE), str(tmp_path / "S.mp3")],
            capture_output=True,
            text=True,
            check=True,
            env=os.environ | terminal,
        ).stdout
        assert out.split("\t", 1)[1].rstrip("\n") == visual_line(text, mode), mode

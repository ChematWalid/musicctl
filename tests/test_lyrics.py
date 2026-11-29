"""Synced lyrics: LRC, tag/sidecar IO, fix/fetch, playback clock and the renderer."""

from __future__ import annotations

import curses
from pathlib import Path

import pytest
from mutagen.id3 import ID3, SYLT, USLT

from musicctl.lyrics import fix as fix_mod
from musicctl.lyrics import live
from musicctl.lyrics.files import decode_sylt, read, write
from musicctl.lyrics.lrc import LyricLine, current_index, is_synced, parse, render
from musicctl.lyrics.player import Playback, _from_state

LRC = "[ar:x]\n[00:01.00]One\n[00:03.50][01:00.00]Chorus\n[00:05.25]<00:05.30>Word <00:05.60>level\n"


def mp3(tmp_path: Path, name: str = "Alpha - One.mp3") -> Path:
    path = tmp_path / name
    path.write_bytes(b"")
    ID3().save(path)
    return path


def test_parse_render_and_current_index() -> None:
    lines = parse(LRC)
    assert [(line.ms, line.text) for line in lines] == [
        (1000, "One"),
        (3500, "Chorus"),
        (5250, "Word level"),
        (60000, "Chorus"),
    ]
    assert parse(render(lines)) == lines
    assert [current_index(lines, ms) for ms in (0, 1000, 4000, 70000)] == [-1, 0, 1, 3]
    assert is_synced(LRC) and not is_synced("just words")
    assert parse("[offset:+500]\n[00:02.00]x")[0].ms == 1500


def test_spotdl_sylt_encoding_is_repaired() -> None:
    assert [line.ms for line in decode_sylt([("a", 59), ("b", 6046), ("c", 8036)])] == [590, 6460, 8360]
    assert [line.ms for line in decode_sylt([("a", 590), ("b", 6460), ("c", 8360)])] == [590, 6460, 8360]


def test_read_priority_and_write(tmp_path: Path) -> None:
    path = mp3(tmp_path)
    tags = ID3(path)
    tags.add(USLT(encoding=3, lang="XXX", desc="", text="One\nChorus"))
    tags.add(SYLT(encoding=3, lang="XXX", format=2, type=1, desc="", text=[("One", 1000), ("Chorus", 3050)]))
    tags.save(path)
    assert read(path).kind == "synced" and not read(path).uslt_synced  # timed only in SYLT
    path.with_suffix(".lrc").write_text("[00:02.00]From lrc\n")
    assert read(path).lines == [LyricLine(2000, "From lrc")]  # .lrc beats SYLT
    write(path, parse(LRC))
    again = read(path)
    assert again.uslt_synced and again.lines == parse(LRC)  # USLT now carries the LRC (what cliamp reads)
    assert parse(path.with_suffix(".lrc").read_text()) == parse(LRC)


def test_fix_embeds_existing_and_fetches_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fixable, missing, unknown = (
        mp3(tmp_path),
        mp3(tmp_path, "Beta - Two.mp3"),
        mp3(tmp_path, "Nobody - Nothing.mp3"),
    )
    fixable.with_suffix(".lrc").write_text("[00:01.00]Hi\n")
    calls: list[tuple[str, str]] = []

    def fake_fetch(artist: str, title: str, duration: int) -> list[LyricLine]:
        calls.append((artist, title))
        return [LyricLine(500, "Fetched")] if artist == "Beta" else []

    monkeypatch.setattr(fix_mod.lrclib, "fetch", fake_fetch)
    report = fix_mod.fix([fixable, missing, unknown])
    assert (report.embedded, report.fetched, report.not_found) == (1, 1, ["Nobody - Nothing"])
    assert calls == [("Beta", "Two"), ("Nobody", "Nothing")]
    assert read(missing).uslt_synced and read(fixable).uslt_synced
    assert fix_mod.state_of(fixable) == "ready"


def test_playback_clock_and_cliamp_state(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [100.0]
    monkeypatch.setattr("musicctl.lyrics.player.time.monotonic", lambda: clock[0])
    state = _from_state(
        {"state": "playing", "position": 10.0, "duration": 200, "track": {"path": "/x.mp3", "title": "T"}}
    )
    clock[0] = 102.5
    assert state.now() == pytest.approx(12.5)
    assert Playback(position=10.0, playing=False, stamp=0).now() == 10.0  # paused: frozen


class FakeWin:
    """Records what the renderer draws."""

    def __init__(self, height: int = 20, width: int = 60) -> None:
        self.size = (height, width)
        self.cells: dict[int, list[tuple[str, int]]] = {}

    def getmaxyx(self) -> tuple[int, int]:
        return self.size

    def addstr(self, row: int, col: int, text: str, attr: int = 0) -> None:
        self.cells.setdefault(row, []).append((text, attr))

    def text(self, row: int) -> str:
        return "".join(t for t, _a in self.cells.get(row, []))


def test_renderer_centres_current_line_with_karaoke_fill() -> None:
    colors = {k: i for i, k in enumerate(live.PALETTE, start=1)}
    win = FakeWin()
    lines = parse("[00:01.00]First line\n[00:03.00]Second line here\n[00:07.00]Third\n")
    live.draw_lines(win, lines, 5000, colors)  # halfway through "Second line here"
    middle = 4 + (20 - 6) // 2
    filled, rest = win.cells[middle]
    assert filled[0] + rest[0] == "Second line here"
    assert filled[1] == colors["accent"] | curses.A_BOLD and len(filled[0]) == len("Second line here") // 2
    assert win.text(middle - 1).strip() == "First line" and win.text(middle + 1).strip() == "Third"


def test_offsets_persist(tmp_path: Path) -> None:
    offsets = live.Offsets(tmp_path)
    offsets.set("/a.mp3", 0.3)
    assert live.Offsets(tmp_path).get("/a.mp3") == 0.3
    offsets.set("/a.mp3", 0.0)
    assert live.Offsets(tmp_path).get("/a.mp3") == 0.0

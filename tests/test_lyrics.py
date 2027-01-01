"""Synced lyrics: LRC, tag/sidecar IO, fix/fetch, playback clock and the renderer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import ID3, SYLT, USLT

from tarab.core.config import MusicConfig, load_config
from tarab.errors import TarabError
from tarab.lyrics import fix as fix_mod
from tarab.lyrics.files import decode_sylt, embed, read, write
from tarab.lyrics.lrc import LyricLine, current_index, is_synced, parse, render
from tarab.lyrics.offsets import Offsets
from tarab.lyrics.player import Playback, _from_state
from tarab.lyrics.sources import LYRIC_SOURCES, FetchedLyrics, TrackQuery
from tarab.lyrics.sources.netease import best_song, parse_yrc
from tarab.lyrics.words import Word, WordLine, estimate, parse_enhanced, render_enhanced, syllables
from tests.fakes import FakeServer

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
    """The times are only in SYLT. An `.lrc` beats SYLT. USLT has the LRC then, which is what cliamp reads."""
    path = mp3(tmp_path)
    tags = ID3(path)
    tags.add(USLT(encoding=3, lang="XXX", desc="", text="One\nChorus"))
    tags.add(SYLT(encoding=3, lang="XXX", format=2, type=1, desc="", text=[("One", 1000), ("Chorus", 3050)]))
    tags.save(path)
    assert read(path).kind == "synced" and not read(path).uslt_synced
    path.with_suffix(".lrc").write_text("[00:02.00]From lrc\n")
    assert read(path).lines == [LyricLine(2000, "From lrc")]
    write(path, parse(LRC), tmp_path / "Playlists")
    again = read(path)
    assert again.uslt_synced and again.lines == parse(LRC)
    assert parse(path.with_suffix(".lrc").read_text()) == parse(LRC)


def test_fix_embeds_existing_and_fetches_missing(
    tmp_path: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second source of lines is tried."""
    fixable, missing, unknown = (
        mp3(tmp_path),
        mp3(tmp_path, "Beta - Two.mp3"),
        mp3(tmp_path, "Nobody - Nothing.mp3"),
    )
    fixable.with_suffix(".lrc").write_text("[00:01.00]Hi\n")
    calls: list[tuple[str, str]] = []

    class FakeLines:
        name = "fakelines"
        provides_words = False

        def fetch(self, query: TrackQuery) -> FetchedLyrics:
            calls.append((query.artist, query.title))
            return FetchedLyrics(lines=[LyricLine(500, "Fetched")] if query.artist == "Beta" else [])

    monkeypatch.setitem(LYRIC_SOURCES._items, "lrclib", FakeLines())
    monkeypatch.setitem(LYRIC_SOURCES._items, "netease", FakeLines())
    report = fix_mod.fix(cfg, [fixable, missing, unknown], fix_mod.FixOptions(fetch_words=False))
    assert (report.embedded, report.fetched, report.not_found) == (1, 1, ["Nobody - Nothing"])
    assert calls == [
        ("Beta", "Two"),
        ("Nobody", "Nothing"),
        ("Nobody", "Nothing"),
    ]
    assert read(missing).uslt_synced and read(fixable).uslt_synced
    assert fix_mod.state_of(fixable) == "ready"


@pytest.mark.parametrize(
    ("artist", "title", "seconds", "duration", "is_it"),
    [
        ("Francesco Zeta", "A New Fairytale", 200, 0, False),
        ("Francesco Zeta", "A New Fairytale", 200, 200, False),
        ("Another", "New", 200, 200, False),
        ("Zeta", "New", 204, 200, False),
        ("Zeta", "New", 202, 200, True),
        ("ZETA feat. Eta", "New (Official Audio)", 200, 0, True),
    ],
)
def test_lrclib_gives_no_lyrics_of_a_song_that_only_resembles_it(
    monkeypatch: pytest.MonkeyPatch,
    fake: tuple[FakeServer, str],
    artist: str,
    title: str,
    seconds: int,
    duration: int,
    is_it: bool,
) -> None:
    """Its search for New by Zeta finds the first of these."""
    server, url = fake
    hit = {"artistName": artist, "trackName": title, "duration": seconds, "syncedLyrics": "[00:01.00]La"}
    server.routes = {("GET", "/get"): {}, ("GET", "/search"): [hit]}
    monkeypatch.setattr("tarab.lyrics.sources.lrclib.API", url)
    found = LYRIC_SOURCES.get("lrclib").fetch(TrackQuery("Zeta", "New", duration))
    assert bool(found.lines) is is_it


@pytest.mark.parametrize("answer", [{"result": None}, {"result": "8f3a"}, ["x"], b"<p>h\xf4tel</p>"])
def test_an_odd_answer_does_not_end_the_run(
    tmp_path: Path,
    cfg: MusicConfig,
    monkeypatch: pytest.MonkeyPatch,
    fake: tuple[FakeServer, str],
    answer: Any,
) -> None:
    server, url = fake
    server.routes = {("GET", path): answer for path in ("/search/get", "/get", "/search")}
    monkeypatch.setattr("tarab.lyrics.sources.netease.API", url)
    monkeypatch.setattr("tarab.lyrics.sources.lrclib.API", url)
    songs = [mp3(tmp_path), mp3(tmp_path, "Beta - Two.mp3")]
    report = fix_mod.fix(cfg, songs, fix_mod.FixOptions(fetch_words=False))
    assert report.states["missing"] == 2 and report.fetched == 0


def test_embedding_leaves_the_lyrics_file_as_it_is(tmp_path: Path) -> None:
    song = mp3(tmp_path)
    text = "[ti:One]\n[00:01.00]<00:01.00>Hello <00:01.50>world\n"
    song.with_suffix(".lrc").write_text(text, encoding="utf-8")
    embed(song, tmp_path)
    assert song.with_suffix(".lrc").read_text(encoding="utf-8") == text
    assert read(song).uslt_synced


def test_lyrics_in_another_encoding_are_not_embedded(tmp_path: Path) -> None:
    song, letters = mp3(tmp_path), "[00:01.00]حبيبي\n".encode("cp1256")
    before = song.read_bytes()
    song.with_suffix(".lrc").write_bytes(letters)
    with pytest.raises(TarabError, match="UTF-8"):
        embed(song, tmp_path)
    assert song.with_suffix(".lrc").read_bytes() == letters and song.read_bytes() == before


def test_playback_clock_and_cliamp_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """While it is paused, the time stands still."""
    clock = [100.0]
    monkeypatch.setattr("tarab.lyrics.player.time.monotonic", lambda: clock[0])
    state = _from_state(
        {"state": "playing", "position": 10.0, "duration": 200, "track": {"path": "/x.mp3", "title": "T"}}
    )
    clock[0] = 102.5
    assert state.now() == pytest.approx(12.5)
    assert Playback(position=10.0, playing=False, stamp=0).now() == 10.0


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


def test_renderer_highlights_word_by_word() -> None:
    """At 4.5 seconds, "Second" is sung, and half of "line"."""
    curses = pytest.importorskip("curses", reason="Python has no curses on Windows", exc_type=ImportError)
    from tarab.lyrics import live

    colors = {k: i for i, k in enumerate(live.PALETTE, start=1)}
    win = FakeWin()
    lines = [
        WordLine(1000, 3000, (Word(1000, "First "), Word(2000, "line"))),
        WordLine(3000, 7000, (Word(3000, "Second "), Word(4000, "line "), Word(5000, "here"))),
        WordLine(7000, 9000, (Word(7000, "Third"),)),
    ]
    live.draw_lines(win, lines, 4500, colors)
    middle = 4 + (20 - 6) // 2
    accent, todo = colors["accent"] | curses.A_BOLD, colors["text"] | curses.A_BOLD
    assert win.cells[middle] == [
        ("Second", accent),
        ("li", accent),
        ("ne", todo),
        ("here", todo),
    ]
    assert win.text(middle - 1).strip() == "First line" and win.text(middle + 1).strip() == "Third"


def test_offsets_persist(tmp_path: Path) -> None:
    offsets = Offsets(tmp_path)
    offsets.set("/a.mp3", 0.3)
    assert Offsets(tmp_path).get("/a.mp3") == 0.3
    offsets.set("/a.mp3", 0.0)
    assert Offsets(tmp_path).get("/a.mp3") == 0.0


def test_enhanced_lrc_roundtrip_and_estimate() -> None:
    """Three syllables take longer than one."""
    words = parse_enhanced("[00:01.00]<00:01.00>Hello <00:01.50>world\n[00:03.00]<00:03.00>Bye\n")
    assert [(w.ms, w.text) for w in words[0].words] == [(1000, "Hello "), (1500, "world")]
    assert words[0].end == 3000 and parse_enhanced(render_enhanced(words))[0].words == words[0].words
    est = estimate([LyricLine(0, "beautiful day"), LyricLine(4000, "x")])
    assert est[0].estimated and [w.ms for w in est[0].words] == [0, 3000]
    assert syllables("beautiful") == 3 and syllables("x") == 1


def test_netease_yrc_and_song_matching() -> None:
    """The length does not fit."""
    yrc = '{"t":0,"c":[{"tx":"credits"}]}\n[16500,3960](16500,600,0)But(17100,150,0), (17250,240,0)I\'ve'
    [line] = parse_yrc(yrc)
    assert (line.ms, line.end, line.text) == (16500, 20460, "But, I've")
    songs = [
        {"id": 1, "name": "Swim (Remix)", "artists": [{"name": "Chase Atlantic"}], "duration": 222000},
        {"id": 2, "name": "Swim", "artists": [{"name": "Chase Atlantic"}], "duration": 222000},
    ]
    assert best_song(songs, TrackQuery("Chase Atlantic", "Swim", 221))["id"] == 2
    assert best_song(songs, TrackQuery("Chase Atlantic", "Swim", 100)) is None


def test_words_step_writes_sidecar_and_caches_misses(
    tmp_path: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing is asked again for a song with lyrics, or one that is known to have none."""
    hit, miss = mp3(tmp_path), mp3(tmp_path, "Nobody - Nothing.mp3")
    asked: list[str] = []

    class FakeWords:
        name = "fakewords"
        provides_words = True

        def fetch(self, query: TrackQuery) -> FetchedLyrics:
            asked.append(query.artist)
            if query.artist != "Alpha":
                return FetchedLyrics()
            return FetchedLyrics(words=[WordLine(0, 1000, (Word(0, "Hi "), Word(500, "there")))])

    monkeypatch.setitem(LYRIC_SOURCES._items, "netease", FakeWords())
    options = fix_mod.FixOptions(fetch_lines=False)
    assert fix_mod.fix(cfg, [hit, miss], options).words == 1
    assert hit.with_name("Alpha - One.words.lrc").read_text().startswith("[00:00.00]<00:00.00>Hi ")
    fix_mod.fix(cfg, [hit, miss], options)
    assert asked == ["Alpha", "Nobody"]


def test_lyrics_fix_and_check_through_the_cli(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tarab.cli import main

    class Nothing:
        name = "nothing"
        provides_words = True

        def fetch(self, query: TrackQuery) -> FetchedLyrics:
            return FetchedLyrics()

    for name in ("lrclib", "netease"):
        monkeypatch.setitem(LYRIC_SOURCES._items, name, Nothing())
    cfg = ["-c", str(sandbox / "config.toml")]
    for argv in (
        ["lyrics", "check"],
        ["lyrics", "fix"],
        ["lyrics", "fix", "--no-words"],
        ["lyrics", "fix", "--no-fetch"],
    ):
        assert main([*cfg, *argv, "--json"]) == 0, argv
        assert json.loads(capsys.readouterr().out)["ok"] is True


def test_lyrics_of_one_song_are_looked_for_again(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tarab.cli import main

    asked: list[str] = []
    answers = [FetchedLyrics(), FetchedLyrics(lines=[LyricLine(1000, "Hello")])]

    class Later:
        name = "later"
        provides_words = True

        def fetch(self, query: TrackQuery) -> FetchedLyrics:
            asked.append(query.artist)
            return answers.pop(0)

    for name in ("lrclib", "netease"):
        monkeypatch.setitem(LYRIC_SOURCES._items, name, Later())
    (sandbox / "config.toml").open("a").write('\n[lyrics]\nline_sources = ["lrclib"]\n')
    tracks = load_config(sandbox / "config.toml").tracks_dir
    song = mp3(tracks, "Juno Reed - Harbour.mp3")

    def fix(*names: str) -> tuple[int, dict[str, Any]]:
        code = main(["-c", str(sandbox / "config.toml"), "lyrics", "fix", "--no-words", "--json", *names])
        return code, json.loads(capsys.readouterr().out)

    assert fix("harbour")[1]["data"]["songs"] == [{"file": song.name, "before": "missing", "now": "missing"}]
    assert fix("harbour")[1]["data"]["songs"] == [{"file": song.name, "before": "missing", "now": "ready"}]
    assert len(asked) == 2, "nobody asked for the other songs, and the first miss did not count"
    code, out = fix("nothing like it")
    assert code != 0 and "not in the library" in out["error"]["message"]


def test_live_without_cliamp_is_an_error_message(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from tarab.cli import main

    pytest.importorskip("curses", reason="Python has no curses on Windows", exc_type=ImportError)
    assert main(["-c", str(sandbox / "config.toml"), "lyrics", "live"]) == 1
    assert "cliamp is not installed" in capsys.readouterr().err


def test_live_without_a_terminal_is_an_error_message(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tarab.cli import main

    pytest.importorskip("curses", reason="Python has no curses on Windows", exc_type=ImportError)
    from tarab.lyrics.player import CliampFollower

    for name in ("start", "stop"):
        monkeypatch.setattr(CliampFollower, name, lambda follower: None)
    monkeypatch.delenv("TERM", raising=False)
    assert main(["-c", str(sandbox / "config.toml"), "lyrics"]) == 2
    assert "needs a terminal" in capsys.readouterr().err

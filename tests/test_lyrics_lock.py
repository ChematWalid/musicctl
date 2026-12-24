"""While lyrics are looked for, the library can be changed, and what was changed meanwhile stays."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.lock import library_lock
from musicctl.lyrics.files import read, words_path, write
from musicctl.lyrics.lrc import LyricLine
from musicctl.lyrics.sources import LYRIC_SOURCES, FetchedLyrics, TrackQuery
from musicctl.lyrics.words import parse_enhanced
from tests.test_lyrics import mp3

NAME = "Alpha - One.mp3"
FOUND = FetchedLyrics(
    lines=[LyricLine(500, "Found")], words=[*parse_enhanced("[00:00.50]<00:00.50>Found <00:00.90>\n")]
)


@pytest.fixture
def song(cfg: MusicConfig) -> Path:
    return mp3(cfg.tracks_dir, NAME)


@pytest.fixture
def meanwhile(monkeypatch: pytest.MonkeyPatch) -> Callable[[Callable[[], None]], None]:
    """What happens while a source is asked for the lines and for the words."""

    def during(happens: Callable[[], None]) -> None:
        class Slow:
            name = "slow"
            provides_words = True

            def fetch(self, query: TrackQuery) -> FetchedLyrics:
                happens()
                return FOUND

        for name in ("lrclib", "netease"):
            monkeypatch.setitem(LYRIC_SOURCES._items, name, Slow())

    return during


def look(sandbox: Path, *more: str) -> int:
    config = ["-c", str(sandbox / "config.toml"), "--json", "--lock-timeout", "0"]
    return main([*config, "lyrics", "fix", NAME, *more])


def test_the_library_is_free_while_a_source_is_asked(
    sandbox: Path, cfg: MusicConfig, song: Path, meanwhile: Callable[[Callable[[], None]], None]
) -> None:
    changed: list[bool] = []

    def like() -> None:
        with library_lock(cfg.state_dir, timeout=0):
            changed.append(True)

    meanwhile(like)
    assert look(sandbox) == 0
    assert len(changed) == 2
    assert read(song).lines == FOUND.lines and words_path(song).is_file()


def test_lyrics_that_came_meanwhile_stay(
    sandbox: Path, cfg: MusicConfig, song: Path, meanwhile: Callable[[Callable[[], None]], None],
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    mine = [LyricLine(1000, "Mine")]

    def write_them() -> None:
        write(song, mine, cfg.playlists_dir)
        words_path(song).write_text("mine", encoding="utf-8")

    meanwhile(write_them)
    assert look(sandbox) == 0
    assert read(song).lines == mine and words_path(song).read_text(encoding="utf-8") == "mine"
    data = json.loads(capsys.readouterr().out)["data"]
    assert (data["fetched"], data["words"]) == (0, 0)


def test_nothing_is_left_beside_a_song_that_was_deleted_meanwhile(
    sandbox: Path, song: Path, meanwhile: Callable[[Callable[[], None]], None]
) -> None:
    before = {path.name for path in song.parent.iterdir()}
    meanwhile(lambda: song.unlink(missing_ok=True))
    look(sandbox, "--no-words")
    assert {path.name for path in song.parent.iterdir()} == before - {NAME}


def test_a_library_that_stays_busy_ends_the_run_with_the_reason(
    sandbox: Path, cfg: MusicConfig, song: Path, meanwhile: Callable[[Callable[[], None]], None],
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    meanwhile(lambda: None)
    with library_lock(cfg.state_dir):
        assert look(sandbox) == 3
    assert "locked" in json.loads(capsys.readouterr().out)["error"]["message"]
    assert not read(song).lines

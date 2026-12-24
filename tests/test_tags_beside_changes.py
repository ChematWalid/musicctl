"""While services are asked for genres, lyrics and names, the library is free, and what was changed meanwhile stays."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.core.lock import library_lock
from musicctl.lyrics.lrc import LyricLine
from musicctl.lyrics.sources import LYRIC_SOURCES, FetchedLyrics, TrackQuery
from musicctl.server import Service
from musicctl.sources import SOURCES
from musicctl.sources.base import RemoteTrack
from musicctl.tagging import GENRE_PROVIDERS, fill
from tests.test_sync_engine import FakeSource, remote

SONG = "Alpha - One.mp3"


def tagged(path: Path, **tags: str) -> Path:
    path.write_bytes(b"")
    ID3().save(path)
    file = EasyID3(path)
    for name, value in tags.items():
        file[name] = value
    file.save()
    return path


class Services:
    """A service for genres and one for lyrics; `happens` is run while one of them is asked."""

    name = "slow"
    min_interval = 0.0
    provides_words = False

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.happens: Callable[[], object] = lambda: None

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def artist_genres(self, cfg: MusicConfig, artist: str) -> list[str]:
        self.asked.append("genres")
        self.happens()
        return ["pop"]

    def fetch(self, query: TrackQuery) -> FetchedLyrics:
        self.asked.append("lyrics")
        self.happens()
        return FetchedLyrics(lines=[LyricLine(500, "Found")])


@pytest.fixture
def services(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> Services:
    slow = Services()
    for name in list(GENRE_PROVIDERS.names()):
        monkeypatch.setitem(GENRE_PROVIDERS._items, name, slow)
    monkeypatch.setitem(LYRIC_SOURCES._items, "lrclib", slow)
    monkeypatch.setitem(LYRIC_SOURCES._items, "netease", slow)
    config = sandbox / "config.toml"
    config.write_text(config.read_text() + "\n[tagging]\nauto_genres = true\n[lyrics]\nafter_sync = true\n")
    return slow


@pytest.fixture
def ask(sandbox: Path, services: Services) -> Callable[..., dict[str, Any]]:
    service = Service(sandbox / "config.toml")
    return lambda *args: service.command(["--lock-timeout", "0", *args])


class WithTags(FakeSource):
    def download(self, cfg: MusicConfig, tracks: list[RemoteTrack], *_: Any) -> list[Path]:
        return [
            tagged(cfg.tracks_dir / f"{t.expected_stem}.mp3", artist=t.artists[0], title=t.title)
            for t in tracks
        ]


def test_a_like_works_while_a_sync_looks_for_genres_and_lyrics(
    cfg: MusicConfig,
    services: Services,
    ask: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for path in cfg.tracks_dir.iterdir():
        path.unlink()
    tagged(cfg.tracks_dir / SONG, artist="Alpha", title="One", genre="Rock")
    monkeypatch.setitem(SOURCES._items, "fake", WithTags([remote("New", "Zeta", "Mix", 1)]))
    answers: list[dict[str, Any]] = []
    services.happens = lambda: answers.append(ask("like", SONG))
    answer = ask("sync", "fake")
    assert answer["ok"], answer["error"]
    assert services.asked[0] == "genres" and "lyrics" in services.asked
    assert answers and all(it["ok"] for it in answers), answers
    assert EasyID3(cfg.tracks_dir / "Zeta - New.mp3")["genre"] == ["Pop"]
    assert [e.filename for e in open_app(cfg).store.load("Liked")] == [SONG]


@pytest.mark.parametrize("args", [["tag", "genres"], ["query", "library | tag genres"]], ids=["tag", "query"])
def test_a_genre_that_came_meanwhile_stays(
    cfg: MusicConfig, services: Services, ask: Callable[..., dict[str, Any]], args: list[str]
) -> None:
    for path in cfg.tracks_dir.iterdir():
        path.unlink()
    song = tagged(cfg.tracks_dir / SONG, artist="Alpha", title="One")

    def edit() -> None:
        with library_lock(cfg.state_dir, timeout=0):
            tagged(song, artist="Alpha", title="One", genre="Mine")

    services.happens = edit
    assert ask(*args)["ok"]
    assert services.asked == ["genres"] and EasyID3(song)["genre"] == ["Mine"]


@pytest.mark.parametrize("deleted", [False, True], ids=["changed", "deleted"])
def test_a_song_that_was_changed_while_it_was_measured_stays_and_is_named(
    cfg: MusicConfig,
    ask: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    deleted: bool,
) -> None:
    for path in cfg.tracks_dir.iterdir():
        path.unlink()
    song, other = (tagged(cfg.tracks_dir / name, title="One") for name in (SONG, "Beta - Two.mp3"))

    def measure(_: str, path: Path) -> tuple[float, float]:
        if path == song:
            with library_lock(cfg.state_dir, timeout=0):
                song.unlink()
                if not deleted:
                    tagged(song, title="A longer title of the user")
        return -10.0, 0.5

    monkeypatch.setattr(fill, "find_bin", lambda _: "ffmpeg")
    monkeypatch.setattr(fill, "measure", measure)
    answer = ask("tag", "gain")
    assert (answer["data"]["tagged"], answer["data"]["failed"]) == (1, 1)
    assert "changed or deleted meanwhile" in json.dumps(answer["meta"]["warnings"])
    assert ID3(other).getall("TXXX") and song.exists() is not deleted
    if not deleted:
        assert not ID3(song).getall("TXXX") and EasyID3(song)["title"] == ["A longer title of the user"]


def test_a_library_that_stays_locked_ends_the_run_once(
    cfg: MusicConfig, ask: Callable[..., dict[str, Any]]
) -> None:
    for path in cfg.tracks_dir.iterdir():
        path.unlink()
    song = tagged(cfg.tracks_dir / SONG, artist="Alpha", title="One")
    with library_lock(cfg.state_dir):
        answer = ask("tag", "genres")
    assert answer["error"]["exit_code"] == 3 and "genre" not in EasyID3(song)

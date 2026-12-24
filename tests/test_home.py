"""`musicctl home`: what to put on now, from what is on this computer."""

from __future__ import annotations

import json
import os
import re
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import build_parser, main
from musicctl.core.config import MusicConfig
from musicctl.core.naming import AUDIO_EXTENSIONS
from musicctl.download.local import TrackIndex, find_track
from musicctl.history.base import Play
from musicctl.history.mpris import MPRIS
from musicctl.services import home, last_played, recommend, suggestions
from musicctl.services.place import Place, Song, Source
from musicctl.services.suggestions import Recommendation

ONE, TWO, THREE = "Alpha - One.mp3", "Beta - Two.mp3", "Gamma - Three.mp3"
NOW = datetime.now(UTC)
ALLOWED = "\n[recommend]\nsuggestions = true\n"


@pytest.fixture(autouse=True)
def offline(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Any connection fails the test. The plays are those that `musicctl watch` notes."""
    configure(sandbox, '\n[history]\nsource = "mpris"\n')

    def connect(*args: Any) -> None:
        pytest.fail(f"Home wants a connection: {args[1:]}")

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", connect)


@pytest.fixture
def ask(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Any:
    """Runs a command and returns its data."""

    def run(*args: str) -> Any:
        capsys.readouterr()
        assert main(["-c", str(sandbox / "config.toml"), "--json", *args]) == 0
        return json.loads(capsys.readouterr().out)["data"]

    return run


def sections(data: Any) -> dict[str, Any]:
    return {section["id"]: section for section in data["sections"]}


def files(section: Any) -> list[str]:
    return [item["file"] for item in section["items"]]


def configure(sandbox: Path, text: str) -> None:
    with (sandbox / "config.toml").open("a") as f:
        f.write(text)


def played(cfg: MusicConfig, name: str, days_ago: float, times: int = 1) -> None:
    artist, title = name.removesuffix(".mp3").split(" - ")
    for i in range(times):
        at = NOW - timedelta(days=days_ago, minutes=i)
        MPRIS.record(cfg, Play(at, artist, title, str(cfg.tracks_dir / name)))


def age(cfg: MusicConfig, name: str, days: float) -> None:
    at = (NOW - timedelta(days=days)).timestamp()
    os.utime(cfg.tracks_dir / name, (at, at))


def found(number: int, artist: str = "New", title: str = "") -> Recommendation:
    url = f"https://music.youtube.com/watch?v={number:011d}"
    return Recommendation(artist, title or f"Song {number}", f"{number:011d}", url, "Alpha - One")


def test_without_any_music_there_are_no_sections(sandbox: Path, ask: Any) -> None:
    for path in (sandbox / "Tracks").iterdir():
        path.unlink()
    data = ask("home")
    assert data.pop("greeting").startswith("Good ")
    assert data == {"sections": [], "songs": 0, "plays": 0}


def test_without_history_there_are_new_songs_and_playlists(sandbox: Path, cfg: MusicConfig, ask: Any) -> None:
    for days, name in enumerate((TWO, ONE, THREE)):
        age(cfg, name, days)
    age(cfg, "Delta - Four.mp3", 40)
    ask("add", str(cfg.tracks_dir / ONE), "-p", "Mix")
    data = ask("home")
    assert (data["songs"], data["plays"]) == (4, 0)
    shown = sections(data)
    assert list(shown) == ["days", "recommended", "new", "playlists"]
    assert files(shown["new"]) == [TWO, ONE, THREE]
    assert [p["name"] for p in shown["playlists"]["items"]] == ["Mix"]
    assert all(section["reason"] for name, section in shown.items() if name == "new")


def test_what_is_played_now_and_what_was_played_once(cfg: MusicConfig, ask: Any) -> None:
    played(cfg, ONE, 1, times=2)
    played(cfg, TWO, 2, times=3)
    played(cfg, THREE, 250, times=6)
    played(cfg, "Delta - Four.mp3", 1)
    shown = sections(ask("home"))
    assert files(shown["on_repeat"]) == [TWO, ONE]
    assert files(shown["forgotten"]) == [THREE]
    row = shown["on_repeat"]["items"][0]
    assert (row["artist"], row["title"], row["plays"]) == ("Beta", "Two", 3)


def test_a_history_of_a_service_is_not_waited_for(sandbox: Path, cfg: MusicConfig, ask: Any) -> None:
    text = (sandbox / "config.toml").read_text()
    (sandbox / "config.toml").write_text(text.replace('source = "mpris"', 'source = "listenbrainz"'))
    played(cfg, ONE, 1, times=2)
    assert files(sections(ask("home"))["on_repeat"]) == [ONE]


def test_the_last_list_goes_on_where_it_stopped(cfg: MusicConfig, ask: Any) -> None:
    for name in (ONE, TWO):
        ask("add", str(cfg.tracks_dir / name), "-p", "Gym")
    songs = tuple(Song(i, str(cfg.tracks_dir / n), n.removesuffix(".mp3")) for i, n in enumerate((ONE, TWO)))
    place = Place(songs, 2, 30.0, source=Source("playlist", "Gym"))
    last_played.save(cfg.state_dir, place)
    [item] = sections(ask("home"))["continue"]["items"]
    assert item == {
        "title": "Gym",
        "source": {"kind": "playlist", "name": "Gym", "artist": None},
        "label": "Beta - Two",
        "file": TWO,
        "seconds": 30.0,
        "position": 2,
        "tracks": 2,
        "left": 1,
    }
    ask("playlist", "delete", "Gym")
    [item] = sections(ask("home"))["continue"]["items"]
    assert (item["title"], item["source"], item["file"]) == ("Gym", None, TWO)
    (cfg.tracks_dir / TWO).unlink()
    [item] = sections(ask("home"))["continue"]["items"]
    assert (item["file"], item["seconds"], item["tracks"]) == (ONE, 0.0, 1)
    (cfg.tracks_dir / ONE).unlink()
    assert "continue" not in sections(ask("home"))


def test_songs_are_recommended_only_when_it_is_allowed(sandbox: Path, cfg: MusicConfig, ask: Any) -> None:
    suggestions.keep(cfg.state_dir, [found(1)])
    section = sections(ask("home"))["recommended"]
    assert (section["asks"], section["items"]) == (True, [])
    ask("config", "set", "recommend.suggestions", "false")
    assert "recommended" not in sections(ask("home"))
    ask("config", "set", "recommend.suggestions", "true")
    section = sections(ask("home"))["recommended"]
    assert (section["asks"], len(section["items"])) == (False, 1)


def test_the_recommended_are_those_of_the_last_search(sandbox: Path, cfg: MusicConfig, ask: Any) -> None:
    configure(sandbox, ALLOWED)
    songs = [found(1), found(2), found(3, "Beta", "Two")]
    suggestions.keep(cfg.state_dir, songs)
    at = (NOW - timedelta(days=3)).timestamp()
    os.utime(cfg.state_dir / suggestions.LAST, (at, at))
    ask("recommend", "dismiss", songs[0].url)
    section = sections(ask("home"))["recommended"]
    assert [item["title"] for item in section["items"]] == ["Song 2"], (
        "one is unwanted, one is in the library"
    )
    assert section["made"] == pytest.approx(at)
    assert section["reason"] == "Because you play Alpha a lot"


def test_a_refresh_finds_others(
    sandbox: Path, cfg: MusicConfig, ask: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(sandbox, ALLOWED)
    suggestions.keep(cfg.state_dir, [found(i) for i in range(5)])

    def radio(script: Path, text: str, what: str) -> list[dict[str, Any]]:
        return [vars(found(i)) for i in range(8)]

    monkeypatch.setattr(recommend, "run_json_helper", radio)
    ask("add", str(cfg.tracks_dir / ONE), "-p", "Mix")
    ask("recommend", "--refresh-cache")
    section = sections(ask("home"))["recommended"]
    assert sorted(item["title"] for item in section["items"]) == ["Song 5", "Song 6", "Song 7"]
    assert main(["-c", str(sandbox / "config.toml"), "recommend", "--refresh-cache", "--daily"]) == 2


def test_a_section_that_fails_does_not_take_the_others_along(
    sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure(sandbox, '\n[recommend]\nsuggestions = "maybe"\n')
    assert main(["-c", str(sandbox / "config.toml"), "--json", "home"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert "new" in sections(answer["data"])
    [warning] = answer["meta"]["warnings"]
    assert "recommend.suggestions must be true or false" in warning


def test_it_greets_by_the_hour() -> None:
    at = {hour: home.greeting(datetime(2026, 12, 23, hour)) for hour in (4, 5, 12, 18)}
    assert at == {4: "Good evening", 5: "Good morning", 12: "Good afternoon", 18: "Good evening"}


def test_there_is_never_too_much(cfg: MusicConfig, ask: Any) -> None:
    for i in range(20):
        (cfg.tracks_dir / f"More - {i}.mp3").write_bytes(b"ID3")
    assert len(sections(ask("home"))["new"]["items"]) == home.MOST_ITEMS
    assert len(home.SECTIONS.names()) <= home.MOST_SECTIONS


def test_a_section_is_a_source_of_songs(cfg: MusicConfig, ask: Any) -> None:
    played(cfg, ONE, 1, times=2)
    assert [row["file"] for row in ask("query", "home on_repeat")["tracks"]] == [ONE]
    config = str(cfg.path)
    assert main(["-c", config, "query", "home forgotten"]) == 1
    assert main(["-c", config, "query", "home nonsense"]) != 0


def test_people_can_read_it(sandbox: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    played(cfg, ONE, 1, times=2)
    assert main(["-c", str(sandbox / "config.toml"), "home"]) == 0
    text = capsys.readouterr().out
    assert "On repeat (What you played most in the last 30 days)\n  Alpha - One" in text
    assert "recommend.suggestions true" in text


@pytest.mark.parametrize(
    ("artist", "title"),
    [
        ("Alpha", "One"),
        ("The Alpha", "one (Official Video)"),
        ("Alpha, Beta", "One"),
        ("Beta", "Remix - Two"),
        ("Loose", "File"),
        ("Alpha", "Two"),
        ("Alpha", ""),
        ("فيروز", "نسم علينا الهوى"),
    ],
)
def test_the_index_finds_what_looking_at_each_file_finds(artist: str, title: str) -> None:
    names = [ONE, "Beta & Alpha - Remix - Two.opus", "loose file.mp3", "فيروز - نسم علينا الهوى.mp3", "x.txt"]
    paths = [Path(name) for name in names if Path(name).suffix in AUDIO_EXTENSIONS]
    slow = find_track(paths, artist.split(",")[0], title)
    assert TrackIndex(names).find(artist, title) == (slow.name if slow else None)


def test_the_index_knows_merged_files() -> None:
    assert TrackIndex([ONE], {"Alpha - Uno.mp3": ONE}).find("Alpha", "Uno") == ONE


def test_the_hint_of_an_empty_library_names_commands_that_work(
    sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert main(["-c", str(sandbox / "config.toml"), "home"]) == 0
    hinted = re.findall(r"`musicctl ([^`]+)`", capsys.readouterr().out)
    assert hinted
    for command in hinted:
        build_parser().parse_args(command.split())

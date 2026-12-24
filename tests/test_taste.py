"""What the user likes, as they said it: where recommendations start as long as there are few plays."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.history.base import Play
from musicctl.history.mpris import MPRIS
from musicctl.services import recommend, setup
from tests.test_daily import MONDAY, Radio
from tests.test_daily import radio as radio

TASTE = ["--genres", "Jazz", "Folk", "--artists", "Mira Vale"]


@pytest.fixture(autouse=True)
def without_songs(sandbox: Path, cfg: MusicConfig) -> None:
    """A new library, whose plays are those that `musicctl watch` notes."""
    for song in cfg.tracks_dir.iterdir():
        song.unlink()
    with (sandbox / "config.toml").open("a") as file:
        file.write('\n[history]\nsource = "mpris"\n')


@pytest.fixture
def ask(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Any:
    """Runs a command, which has to succeed, and returns its data."""

    def run(*args: str) -> Any:
        capsys.readouterr()
        assert main(["-c", str(sandbox / "config.toml"), "--json", *args]) == 0
        return json.loads(capsys.readouterr().out)["data"]

    return run


def play(cfg: MusicConfig, songs: int) -> None:
    """So many different songs were heard once."""
    for i in range(songs):
        MPRIS.record(cfg, Play(artist="Juno Reed", title=f"Tide {i}", played_at=MONDAY.astimezone()))


def recommended(ask: Any) -> Any:
    return next((it for it in ask("home")["sections"] if it["id"] == "recommended"), None)


def test_a_new_user_gets_recommendations_and_a_playlist_without_a_play(ask: Any, radio: Radio) -> None:
    told = ask("setup", *TASTE)["taste"]
    assert (told["genres"], told["artists"]) == (["Jazz", "Folk"], ["Mira Vale"])
    assert radio.seeds == [], "saying it sends nothing"
    assert recommended(ask)["asks"], "Home asks first"

    assert len(ask("recommend", "--refresh-cache")["recommendations"]) == 15
    assert ask("recommend", "--from-history")["recommendations"], "as Discover asks"
    made = ask("recommend", "--daily")
    assert made["downloaded"] == 20
    assert all(sorted(seeds) == ["Folk", "Jazz", "Mira Vale"] for seeds in radio.seeds)
    assert made["daily"]["reason"].startswith("Because you like ")
    assert {"Jazz", "Folk", "Mira Vale"} == set(
        made["daily"]["reason"].removeprefix("Because you like ").replace(" and ", ", ").split(", ")
    )


@pytest.mark.parametrize(("played", "songs"), [(0, 0), (1, 1), (8, 1), (9, 2), (33, 5), (100, 5)])
def test_plays_take_its_place_step_by_step(
    ask: Any, cfg: MusicConfig, radio: Radio, played: int, songs: int
) -> None:
    ask("setup", "--genres", "Jazz", "Folk", "Soul", "--artists", "Mira Vale", "Ada", "Bo")
    play(cfg, played)
    ask("recommend")
    [seeds] = radio.seeds
    assert len(seeds) == 5
    assert sum(seed.startswith("Juno Reed - ") for seed in seeds) == songs


def test_the_reason_names_both(ask: Any, cfg: MusicConfig, radio: Radio) -> None:
    ask("setup", "--genres", "Jazz")
    play(cfg, 3)
    reason = ask("recommend", "--daily")["daily"]["reason"]
    assert reason == "Because you like Jazz, and play Juno Reed a lot"


def test_home_says_why(ask: Any, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    ask("setup", "--genres", "Jazz", "--recommendations", "on")
    song = {"artist": "New", "title": "Song", "url": "https://music.youtube.com/watch?v=00000000001"}
    monkeypatch.setattr(recommend, "run_json_helper", lambda *args, **options: [song | {"seed": "Jazz"}])
    ask("recommend", "--refresh-cache")
    found = recommended(ask)
    assert (found["reason"], len(found["items"])) == ("Because you like Jazz", 1)
    assert "days" in {it["id"] for it in ask("home")["sections"]}, "today's playlist can be made"


def test_without_anything_it_says_what_to_do(
    sandbox: Path, radio: Radio, capsys: pytest.CaptureFixture[str]
) -> None:
    for command in (["recommend"], ["recommend", "--from-history"], ["recommend", "--daily"]):
        capsys.readouterr()
        assert main(["-c", str(sandbox / "config.toml"), "--json", *command]) == 1
        error = json.loads(capsys.readouterr().out)["error"]
        assert (error["type"], error["action"]) == ("NothingYetError", "choose_taste")
        assert (
            error["message"] == "There is nothing to start from yet. Say what you like, or play some music."
        )
    assert radio.seeds == []


def test_it_can_be_changed_and_taken_back(ask: Any, cfg: MusicConfig) -> None:
    ask("setup", "--genres=Jazz", "--genres=Folk", "--artists=-M-")
    assert ask("setup", "--genres", "Soul")["taste"]["artists"] == ["-M-"]
    ask("config", "set", "recommend.artists", '["Ada"]')
    assert ask("setup")["taste"]["artists"] == ["Ada"]
    empty = ask("setup", "--genres", "--artists")["taste"]
    assert (empty["genres"], empty["artists"]) == ([], [])


def test_a_name_counts_once_in_its_known_spelling(ask: Any, cfg: MusicConfig) -> None:
    told = ask("setup", "--genres", "jazz", "Jazz", "zeuhl", "Zeuhl", "--artists", "mira vale", "Mira Vale")
    assert told["taste"]["genres"] == ["Jazz", "zeuhl"]
    assert told["taste"]["artists"] == ["mira vale"]


def test_what_the_library_has_is_offered_first(ask: Any, cfg: MusicConfig) -> None:
    for title, genre in (("One", "Shoegaze"), ("Two", "Shoegaze"), ("Three", "Jazz")):
        song = cfg.tracks_dir / f"Ada - {title}.mp3"
        song.write_bytes(b"")
        ID3().save(song)
        tags = EasyID3(song)
        tags["artist"], tags["genre"] = "Ada", genre
        tags.save()
    offered = ask("setup")["taste"]
    assert offered["known_genres"][:2] == ["Shoegaze", "Jazz"]
    assert offered["known_genres"].count("Jazz") == 1 and "Rock" in offered["known_genres"]
    assert offered["known_artists"] == ["Ada"]


def test_artists_are_looked_for_only_when_asked(ask: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    def helper(script: Path, text: str, what: str) -> list[str]:
        asked.append(text)
        return ["Mira Vale", "Mira"]

    monkeypatch.setattr(setup, "run_json_helper", helper)
    assert ask("setup")["found_artists"] is None and asked == []
    assert ask("setup", "--find-artist", "mira")["found_artists"] == ["Mira Vale", "Mira"]
    assert asked == ["mira"]


@pytest.mark.parametrize("line", ['genres = "Jazz"', "artists = [1]"])
def test_a_setting_that_means_nothing_is_named(
    sandbox: Path, capsys: pytest.CaptureFixture[str], line: str
) -> None:
    with (sandbox / "config.toml").open("a") as file:
        file.write(f"\n[recommend]\n{line}\n")
    assert main(["-c", str(sandbox / "config.toml"), "recommend"]) != 0
    assert "Config key recommend." in capsys.readouterr().err

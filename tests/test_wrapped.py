"""Your year in music: every chapter with a known result, and the command."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.manifest import load_manifest
from musicctl.history import Play, journal
from musicctl.history.mpris import MPRIS
from musicctl.services.wrapped import CHAPTERS, wrapped
from musicctl.smart.context import EvalContext
from musicctl.smart.tags import Tags
from tests.conftest import read_time_zone

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
JUNO, MIRA, ADA = ("Juno Reed", "Harbour"), ("Mira Vale", "Tides"), ("Ada Finch", "Lanterns")


@pytest.fixture(autouse=True)
def behind_utc(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Local time is ten hours behind UTC."""
    monkeypatch.setenv("TZ", "XXX+10")
    read_time_zone()
    yield
    monkeypatch.undo()
    read_time_zone()


def at(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> datetime:
    """Local time."""
    return datetime(year, month, day, hour, minute, tzinfo=UTC) + timedelta(hours=10)


def play(when: datetime, song: tuple[str, str] = JUNO, heard: int = 100, **more: Any) -> Play:
    return Play(when, *song, player="spotify", heard=heard, **more)


def review(cfg: MusicConfig, plays: list[Play], year: int | None = None, **tags: Tags) -> dict[str, Any]:
    """The review, its chapters by id. `tags` are of the songs named by their title."""
    journal.append(cfg.state_dir / journal.IMPORTED, map(journal.row_of, plays))
    ctx = EvalContext(cfg, open_app(cfg).store, now=NOW)
    ctx.tags = {}
    for title, known in tags.items():
        name = f"{known.artist} - {title}.mp3"
        (cfg.tracks_dir / name).write_bytes(b"")
        ctx.tags[name] = known
    made = wrapped(ctx, year)
    json.dumps(made)  # the window gets it as JSON
    return made | {"chapters": {it["id"]: it for it in made["chapters"]}}


def names(rows: list[dict[str, Any]]) -> list[tuple[str, int]]:
    return [(row.get("name") or row["title"], row["plays"]) for row in rows]


# ---- The year -------------------------------------------------------------------------


def test_a_year_begins_and_ends_in_local_time(cfg: MusicConfig) -> None:
    plays = [play(at(2025, 12, 31, 23, 59)), play(at(2026, 1, 1, 0, 0), MIRA), play(at(2026, 12, 19), ADA)]
    made = review(cfg, plays)
    assert (made["year"], made["years"], made["complete"]) == (2026, [2025, 2026], False)
    assert made["first"].startswith("2026-01-01T00:00:00")
    assert made["chapters"]["first"]["data"]["title"] == "Tides"
    last = review(cfg, [], 2025)
    assert last["complete"] and last["chapters"]["time"]["data"]["plays"] == 1


def test_a_leap_year_has_its_day(cfg: MusicConfig) -> None:
    days = [at(2024, 2, 28), at(2024, 2, 29), at(2024, 3, 1), at(2024, 3, 3)]
    made = review(cfg, [play(day) for day in days], 2024)["chapters"]
    assert made["streak"]["data"] == {"days": 3, "from": "2024-02-28", "to": "2024-03-01"}
    assert made["time"]["data"]["days"] == 4


def test_an_empty_year_says_so(cfg: MusicConfig) -> None:
    made = review(cfg, [play(at(2025, 5, 1))])
    assert made["chapters"] == {} and made["first"] is None and made["estimated"] == 0
    assert "no plays of 2026" in made["note"] and "2025" in made["note"] and made["action"] == "count_plays"
    assert review(cfg, [], 1800)["chapters"] == {}


def test_one_play_makes_no_habits(cfg: MusicConfig) -> None:
    made = review(cfg, [play(at(2026, 12, 8))])["chapters"]
    assert list(made) == ["time", "first", "songs", "artists"]


def test_a_play_from_the_future_is_not_counted(cfg: MusicConfig) -> None:
    made = review(cfg, [play(at(2026, 12, 8)), play(at(2026, 12, 30)), play(at(2031, 1, 1))])
    assert made["years"] == [2026] and made["chapters"]["time"]["data"]["plays"] == 1


# ---- Chapters -------------------------------------------------------------------------


def test_time_is_compared_with_the_same_part_of_the_year_before(cfg: MusicConfig) -> None:
    before = [
        play(at(2025, 1, 1)),
        play(at(2025, 12, 20, 1)),
        play(at(2025, 12, 20, 3)),
        play(at(2025, 12, 31)),
    ]
    chapter = review(cfg, [*before, play(at(2026, 1, 2)), play(at(2026, 1, 2, 13), heard=3500)])["chapters"][
        "time"
    ]
    assert chapter["data"] == {
        "plays": 2,
        "seconds": 3600,
        "days": 1,
        "before": {"year": 2025, "plays": 2, "seconds": 200, "days": 2},  # it is 2:00 on 20 December here
    }
    assert chapter["headline"] == "You listened for 1 h: 2 plays on 1 day."
    assert chapter["note"] == ""


def test_a_year_that_was_not_all_recorded_is_no_comparison(cfg: MusicConfig) -> None:
    chapter = review(cfg, [play(at(2025, 11, 1)), play(at(2026, 1, 1))])["chapters"]["time"]
    assert chapter["data"]["before"] is None


def test_it_says_since_when_there_are_plays_and_what_is_estimated(cfg: MusicConfig) -> None:
    estimated = Play(at(2026, 12, 8), *JUNO, duration=300, player="mpv")
    unknown = Play(at(2026, 12, 9), *JUNO, player="mpv")
    made = review(cfg, [play(at(2024, 5, 1)), estimated, unknown, play(at(2026, 12, 10))])
    assert made["estimated"] == 0.75 and made["note"] == "Plays are known since 8 December."
    note = made["chapters"]["time"]["note"]
    assert "since 8 December" in note and "75% of the time is estimated" in note and "1 of 3 plays" in note
    assert "first known song" in made["chapters"]["first"]["headline"]


def test_songs_rank_by_plays_then_time_and_know_their_file(cfg: MusicConfig) -> None:
    plays = [play(at(2026, 1, 1), JUNO, 100), play(at(2026, 1, 2), MIRA, 200), play(at(2026, 1, 3), ADA, 50)]
    plays += [play(at(2026, 1, 4), ADA, 50)]
    tides = Tags(artist="Juno Reed, Mira Vale", title="Tides", artists=("Juno Reed", "Mira Vale"))
    made = review(cfg, plays, Tides=tides)["chapters"]
    assert names(made["songs"]["data"]["top"]) == [("Lanterns", 2), ("Tides", 1), ("Harbour", 1)]
    file = "Juno Reed, Mira Vale - Tides.mp3"  # the play names only one of its artists
    assert [row["file"] for row in made["songs"]["data"]["top"]] == [None, file, None]
    assert made["songs"]["files"] == [file]
    assert names(made["artists"]["data"]["top"]) == [("Juno Reed", 2), ("Ada Finch", 2), ("Mira Vale", 1)]


def test_artists_have_a_first_play_and_a_month(cfg: MusicConfig) -> None:
    days = [at(2025, 7, 4), at(2026, 1, 1), at(2026, 3, 1), at(2026, 3, 2)]
    data = review(
        cfg, [play(day, ("JUNO REED" if i else "Juno Reed", "Harbour")) for i, day in enumerate(days)]
    )
    [row] = data["chapters"]["artists"]["data"]["top"]
    assert (row["name"], row["plays"], row["seconds"], row["month"]) == ("Juno Reed", 3, 300, 3)
    assert row["first_played"].startswith("2025-07-04") and row["file"] is None


def test_albums_and_genres_come_from_the_library_or_the_play(cfg: MusicConfig) -> None:
    tags = Tags(artist="Mira Vale", title="Tides", album="Coast", album_artist="Various", genre="Pop")
    plays = [play(at(2026, 1, day), MIRA, album="Coast (Deluxe)") for day in (1, 2)]
    plays += [play(at(2026, 1, 3), JUNO, album="Bay"), play(at(2026, 1, 4), ADA)]
    made = review(cfg, plays, Tides=tags)["chapters"]
    albums = made["albums"]
    assert [(r["name"], r["artist"], r["plays"]) for r in albums["data"]["top"]] == [
        ("Coast", "Various", 2),
        ("Bay", "Juno Reed", 1),
    ]
    assert albums["note"].startswith("1 play")
    assert names(made["genres"]["data"]["top"]) == [("Pop", 2)]
    assert made["genres"]["note"] == "The genre is known for 2 of 4 plays."


def test_playlists_are_those_that_were_started(cfg: MusicConfig) -> None:
    sources = ("playlist:Gym", "playlist:Gym", "artist:Mira Vale", "", "radio:new")
    plays = [play(at(2026, 1, day), source=source) for day, source in enumerate(sources, 1)]
    chapter = review(cfg, plays)["chapters"]["playlists"]
    assert names(chapter["data"]["top"]) == [("Gym", 2)] and chapter["data"]["top"][0]["exists"] is False
    assert "2 of 5 plays" in chapter["note"]


def test_discoveries_need_an_earlier_year(cfg: MusicConfig) -> None:
    plays = [play(at(2026, 1, 1)), play(at(2026, 2, 1), MIRA), play(at(2026, 2, 2), MIRA)]
    plays += [play(at(2026, 2, 3), ("Juno Reed", "Rain")), play(at(2026, 2, 4), ADA)]
    assert "discoveries" not in review(cfg, plays)["chapters"]
    chapter = review(cfg, [play(at(2025, 3, 1))])["chapters"]["discoveries"]
    data = chapter["data"]
    assert (data["new_songs"], data["new_artists"]) == (3, 2)
    assert (data["share_of_songs"], data["share_of_artists"]) == (3 / 4, 2 / 3)
    assert names(data["artists"]) == [("Mira Vale", 2), ("Ada Finch", 1)]
    assert "1 March 2025" in chapter["note"]


def weekly(first: datetime, weeks: int, song: tuple[str, str]) -> list[Play]:
    return [play(first + timedelta(weeks=i), song) for i in range(weeks)]


def test_friends_stay_or_come_back(cfg: MusicConfig) -> None:
    always = weekly(at(2025, 1, 1), 100, JUNO)
    data = review(cfg, [*always, play(at(2025, 6, 1), MIRA), play(at(2026, 3, 1), MIRA)])["chapters"][
        "loyal"
    ]["data"]
    assert data["years"] == [2025, 2026]
    assert names(data["always"]) == [("Juno Reed", 47), ("Mira Vale", 1)]
    [back] = data["comebacks"]
    assert (back["name"], back["silent_days"], back["back_on"]) == ("Mira Vale", 273, "2026-03-01")


def test_a_gap_in_the_record_is_no_silence(cfg: MusicConfig) -> None:
    plays = [play(at(2024, 6, 1)), play(at(2024, 6, 1, 13), MIRA), play(at(2026, 12, 8))]
    assert "loyal" in review(cfg, plays)["chapters"]  # in both years
    assert review(cfg, [])["chapters"]["loyal"]["data"]["comebacks"] == []


def test_the_busiest_day_is_that_with_most_time(cfg: MusicConfig) -> None:
    plays = [play(at(2026, 1, 1, hour), heard=60) for hour in (1, 2, 3)]
    plays += [play(at(2026, 5, 2, 23), MIRA, 3600), play(at(2026, 5, 3, 0), MIRA, 60)]
    data = review(cfg, plays)["chapters"]["day"]["data"]
    assert (data["day"], data["plays"], data["seconds"]) == ("2026-05-02", 1, 3600)


@pytest.mark.parametrize(("player", "text"), [("spotify", "3 times"), ("cliamp", "at least 3 times")])
def test_repeats_claim_no_more_than_the_players_tell(cfg: MusicConfig, player: str, text: str) -> None:
    plays = [Play(at(2026, 5, 2, hour), *JUNO, player=player, heard=100) for hour in (9, 10, 11)]
    plays += [play(at(2026, 5, 3, 1)), play(at(2026, 5, 4), MIRA)]
    chapter = review(cfg, plays)["chapters"]["repeat"]
    assert (chapter["data"]["plays"], chapter["data"]["day"]) == (3, "2026-05-02")
    assert text in chapter["headline"] and chapter["data"]["at_least"] is (player == "cliamp")
    assert bool(chapter["note"]) is (player == "cliamp")
    assert ("at least" in chapter["headline"]) is (player == "cliamp")


def test_the_clock_is_local(cfg: MusicConfig) -> None:
    plays = [play(at(2026, 5, 1 + i, 23)) for i in range(19)]
    assert "clock" not in review(cfg, plays)["chapters"]
    data = review(cfg, [play(at(2026, 5, 30, 6))])["chapters"]["clock"]["data"]  # a Saturday
    assert (data["hours"][23], data["hours"][6], sum(data["hours"])) == (19, 1, 20)
    assert (data["hour"], data["habit"]) == (23, "a night owl")
    assert data["weekdays"] == [3, 3, 2, 2, 3, 4, 3] and data["weekday"] == 5


def test_every_month_has_its_favourites(cfg: MusicConfig) -> None:
    plays = [
        play(at(2026, 1, 31, 23)),
        play(at(2026, 2, 1), MIRA),
        play(at(2026, 2, 2), MIRA),
        play(at(2026, 2, 3)),
    ]
    chapter = review(cfg, plays)["chapters"]["months"]
    rows = chapter["data"]["months"]
    assert [(r["month"], r["plays"], r["artist"]["name"], r["song"]["title"]) for r in rows] == [
        (1, 1, "Juno Reed", "Harbour"),
        (2, 3, "Mira Vale", "Tides"),
    ]
    assert chapter["headline"].startswith("February")


def test_decades_and_the_listening_age(cfg: MusicConfig) -> None:
    old, new = (
        Tags(artist="Mira Vale", title="Tides", year=1994),
        Tags(artist="Juno Reed", title="Harbour", year=2024),
    )
    plays = [play(at(2026, 1, 1 + i), MIRA) for i in range(20)] + [
        play(at(2026, 3, 1)),
        play(at(2026, 3, 2), ADA),
    ]
    chapter = review(cfg, plays, Tides=old, Harbour=new)["chapters"]["decades"]
    data = chapter["data"]
    assert [(r["decade"], r["plays"]) for r in data["decades"]] == [(1990, 20), (2020, 1)]
    assert (data["from"], data["to"], data["age"]) == (1994, 1998, 2026 - 1996 + 18)
    assert "1 of 22 plays" in chapter["note"]


# ---- The command ----------------------------------------------------------------------


def run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), "wrapped", *args])


@pytest.fixture
def played(cfg: MusicConfig) -> MusicConfig:
    """45 plays of 2020 with something for every chapter that needs no tags."""
    plays = weekly(at(2019, 1, 1), 90, ("Alpha", "One"))
    plays += [play(at(2020, 2, 1, hour), ("Beta", "Two"), source="playlist:Gym") for hour in range(4)]
    plays += [play(at(2020, 2, 2), ("Zed", "Not here"), album="Bay"), play(at(2019, 2, 2), ("Beta", "Two"))]
    journal.append(cfg.state_dir / journal.IMPORTED, map(journal.row_of, plays))
    return cfg


def test_the_text_has_every_chapter(
    played: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(sandbox, "2020") == 0
    text = capsys.readouterr().out
    assert text.startswith("Your year in music: 2020\n")
    for title in ("YOUR TOP SONGS", "YOUR DISCOVERIES", "OLD FRIENDS", "ON REPEAT", "YOUR LISTENING CLOCK"):
        assert title in text
    assert "1. Alpha - One" in text and "back on 1 Feb 2020 after 364 days" in text
    assert run(sandbox, "2020", "--only", "songs, clock", "--json") == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert [it["id"] for it in data["chapters"]] == ["songs", "clock"] and data["saved"] is None
    assert run(sandbox, "1999") == 0 and "no plays of 1999" in capsys.readouterr().out
    assert run(sandbox, "--only", "nope") == 2


def test_the_playlist_is_kept_updated_and_can_be_undone(
    played: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = played.playlists_dir / "Top Songs 2020.m3u8"

    def songs() -> list[str]:
        return [entry.filename for entry in open_app(played).store.load(path.stem)]

    def pins() -> list[str]:
        return [pin["file"] for pin in load_manifest(played.state_dir).get(path.stem, [])]

    assert main(["-c", str(sandbox / "config.toml"), "-n", "wrapped", "2020", "--save"]) == 0
    assert not path.exists()
    capsys.readouterr()
    assert run(sandbox, "2020", "--save", "--only", "clock", "--json") == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert [it["id"] for it in data["chapters"]] == ["clock"]
    assert (data["saved"]["playlist"], data["saved"]["songs"], data["saved"]["missing"]) == (path.stem, 2, 1)
    assert songs() == pins() == ["Alpha - One.mp3", "Beta - Two.mp3"]
    more = [play(at(2020, 7, 1 + i // 24, i % 24), ("Gamma", "Three")) for i in range(60)]
    journal.append(played.state_dir / journal.IMPORTED, map(journal.row_of, more))
    (played.tracks_dir / "Beta - Two.mp3").unlink()
    assert run(sandbox, "2020", "--save") == 0
    assert songs() == pins() == ["Gamma - Three.mp3", "Alpha - One.mp3"]
    assert not (played.playlists_dir / "Top Songs 2020 (2).m3u8").exists()
    assert main(["-c", str(sandbox / "config.toml"), "undo", path.stem]) == 0
    assert songs()[0] == "Alpha - One.mp3"
    assert run(sandbox, "1999", "--save") == 1


def test_what_the_watcher_counts_is_in_the_review(cfg: MusicConfig) -> None:
    MPRIS.record(cfg, Play(at(2026, 5, 1), *JUNO, player="mpv", duration=200, source="playlist:Gym"))
    MPRIS.note(cfg, Play(at(2026, 5, 1), *JUNO, player="mpv", heard=150))
    made = review(cfg, [])["chapters"]
    assert made["time"]["data"]["seconds"] == 150 and names(made["playlists"]["data"]["top"]) == [("Gym", 1)]


def test_every_chapter_is_described_in_the_guide() -> None:
    guide = (Path(__file__).parent.parent / "docs" / "GUIDE.md").read_text(encoding="utf-8")
    assert [name for name in CHAPTERS if f"| `{name}` |" not in guide] == []


def test_50000_plays_do_not_take_long(cfg: MusicConfig) -> None:
    start = at(2024, 1, 1)
    plays = [
        play(start + timedelta(minutes=30 * i), (f"Artist {i % 300}", f"Song {i % 2000}"))
        for i in range(50_000)
    ]
    review(cfg, plays, 2026)
    took = []
    for _ in range(3):
        ctx = EvalContext(cfg, open_app(cfg).store, now=NOW)
        ctx.tags = {}
        began = time.process_time()
        assert len(wrapped(ctx, 2025)["chapters"]) > 8
        took.append(time.process_time() - began)
    assert min(took) < 2  # it is less than one, but not on a computer that is busy with other tests

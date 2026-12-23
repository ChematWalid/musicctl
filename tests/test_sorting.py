"""Sorting songs: each key, both directions, what is empty, equal ones, and the same order as the window."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from mutagen.easyid3 import EasyID3

from musicctl.core.config import MusicConfig
from musicctl.core.manifest import load_manifest, pin_track
from musicctl.core.naming import sort_text
from musicctl.errors import UsageError
from musicctl.query.text import track_table
from musicctl.services.place import Place
from musicctl.smart.context import Candidate
from musicctl.smart.sorting import SORTERS, sort_tracks
from musicctl.smart.tags import TagCache, Tags, read_tags
from tests.test_language import Cli
from tests.test_language import cli as cli  # fixture
from tests.test_playlist_command import A, B, C, D, call, write
from tests.test_query import lib as lib  # fixture
from tests.test_query import titles
from tests.test_smart import library as library  # fixture

SHARED = Path(__file__).parent / "golden" / "sorting.json"
ALPHA, BETA = "Alpha - One.mp3", "Beta - Two.mp3"


def song(n: int, title: str, artist: str = "", tags: Tags | None = None, **values: Any) -> Candidate:
    tags = tags or Tags()
    label = f"{artist} - {title}" if artist else title
    return Candidate(f"{n}.mp3", label, artist, title, tags.duration, values.pop("added", 0), tags, **values)


def played(day: int) -> datetime:
    return datetime(2026, 1, day, tzinfo=UTC)


def songs() -> list[Candidate]:
    """Ties, empty values, accents, a leading article, two scripts, numbers on discs."""
    debut, vespertine = Tags(album="Début", year=1993), Tags(album="Vespertine", year=2001, duration=200)
    return [
        song(1, "Zebra", "The Beatles", Tags(album="The White Album", disc=2, track=3, year=1968), plays=3),
        song(2, "apple", "beatles", Tags(album="White Album", disc=1, track=10, duration=100), added=5.5),
        song(3, "Élan", "Björk", debut, added=1700000000.123456, plays=3, last_played=played(2)),
        song(4, "Elan", "Bjork", vespertine, added=1700000000.1231, last_played=played(1)),
        song(5, "elan", "", Tags(genre="Électro"), plays=10, last_played=played(3)),
        song(6, "حبيبي", "فيروز", Tags(album="White Album", disc=1, track=2, genre="electro", duration=100)),
        song(7, "أغنية", "فَيروز", Tags(genre="Arabic", duration=3), added=5.5, plays=1),
        song(8, "The", "The The", Tags(album="the  white ALBUM", disc=1, track=2, year=2001)),
        song(9, "Straße", "Ärzte"),
        song(10, "Strasse", "Arzte", Tags(album="Zoo"), added=1700000000.9),
        song(11, "The Zebra", "Zz Top 😀", Tags(album="Zoo", track=1), plays=3, last_played=played(2)),
        song(12, "", "\U0001d504 Ａ", Tags(genre="\uff21")),
    ]


def test_the_window_sorts_like_musicctl() -> None:
    """The file is read by the tests of the window too. `UPDATE_GOLDEN=1` writes it."""
    orders = {}
    for key in sorted(SORTERS):
        for reverse in (False, True):
            tracks = songs()
            sort_tracks(tracks, key, reverse)
            orders[f"{key} --reverse" if reverse else key] = [int(t.filename[:-4]) for t in tracks]
    shared = {"tracks": track_table(songs(), {"b.mp3"}, with_plays=True)[0], "orders": orders}
    if os.environ.get("UPDATE_GOLDEN"):
        SHARED.write_text(json.dumps(shared, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    assert json.loads(SHARED.read_text(encoding="utf-8")) == shared


@pytest.mark.parametrize(
    ("key", "expected", "reverse"),
    [
        # An article, accents and case do not count, and equal ones stay in order.
        ("title", [2, 3, 4, 5, 9, 10, 8, 1, 11, 7, 6, 12], [6, 7, 1, 11, 8, 9, 10, 3, 4, 5, 2, 12]),
        ("plays", [5, 1, 3, 11, 7, 2, 4, 6, 8, 9, 10, 12], [2, 4, 6, 8, 9, 10, 12, 7, 1, 3, 11, 5]),
        # What is not known is last in both directions.
        ("last_played", [5, 3, 11, 4, 1, 2, 6, 7, 8, 9, 10, 12], [4, 3, 11, 5, 1, 2, 6, 7, 8, 9, 10, 12]),
        ("year", [1, 3, 4, 8, 2, 5, 6, 7, 9, 10, 11, 12], [4, 8, 3, 1, 2, 5, 6, 7, 9, 10, 11, 12]),
        ("duration", [7, 2, 6, 4, 1, 3, 5, 8, 9, 10, 11, 12], [4, 2, 6, 7, 1, 3, 5, 8, 9, 10, 11, 12]),
        ("album", [3, 4, 6, 8, 2, 1, 10, 11, 5, 7, 9, 12], [11, 10, 1, 2, 6, 8, 4, 3, 5, 7, 9, 12]),
        ("genre", [12, 7, 5, 6, 1, 2, 3, 4, 8, 9, 10, 11], [5, 6, 7, 12, 1, 2, 3, 4, 8, 9, 10, 11]),
        ("added", [10, 3, 4, 2, 7, 1, 5, 6, 8, 9, 11, 12], [2, 7, 3, 4, 10, 1, 5, 6, 8, 9, 11, 12]),
    ],
)
def test_each_key_in_both_directions(key: str, expected: list[int], reverse: list[int]) -> None:
    for backwards, order in ((False, expected), (True, reverse)):
        tracks = songs()
        sort_tracks(tracks, key, backwards)
        assert [int(t.filename[:-4]) for t in tracks] == order, f"{key} {backwards}"


def test_an_artist_is_sorted_by_tag_then_album_and_title() -> None:
    tracks = [
        song(1, "B", "The Cure", Tags(album="Wish")),
        song(2, "A", "Cure", Tags(album="Wish")),
        song(3, "C", "the cure", Tags(album="Disintegration")),
        song(4, "A", "Abba"),
    ]
    tracks[3].label = "Zz - A"  # the file may be called anything
    sort_tracks(tracks, "artist")
    assert [t.filename for t in tracks] == ["4.mp3", "3.mp3", "2.mp3", "1.mp3"]
    assert sort_text("The") == "the" and sort_text("  The   Cure ") == "cure"


def test_disc_and_track_are_read_and_old_caches_too(library: MusicConfig) -> None:
    path = library.tracks_dir / ALPHA
    cache = TagCache(library.state_dir)
    cache.scan(library.tracks_dir)
    cache.save()
    audio = EasyID3(path)  # type: ignore[no-untyped-call]
    audio.update({"discnumber": "2/2", "tracknumber": "07/12"})
    audio.save()
    assert (read_tags(path).disc, read_tags(path).track) == (2, 7)
    # A cache of the version before has everything but the new fields.
    stored = json.loads(cache.path.read_text())
    stored[ALPHA] = {k: v for k, v in stored[ALPHA].items() if k not in ("disc", "track")}
    stored[ALPHA]["mtime"] = path.stat().st_mtime
    cache.path.write_text(json.dumps(stored))
    assert TagCache(library.state_dir).get(path).track == 7


def test_list_sorts_and_keeps_the_positions(lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    write(lib, "Mix", B, A, C, A)
    rows = call(lib, capsys, "list", "Mix", "--sort", "title")["data"]
    assert [(r["index"], r["file"]) for r in rows] == [(2, A), (4, A), (3, C), (1, B)]
    assert rows[0]["plays"] is None and rows[0]["genre"] == "Rock" and rows[0]["year"] == 2001
    rows = call(lib, capsys, "list", "Mix", "--sort", "title", "--reverse")["data"]
    assert [r["index"] for r in rows] == [1, 3, 2, 4]
    rows = call(lib, capsys, "list", "--sort", "plays")["data"]
    assert [(r["title"], r["plays"]) for r in rows] == [("One", 3), ("Two", 1), ("Four", 0), ("Three", 0)]
    rows = call(lib, capsys, "list", "--with", "plays", "--where=title:one")["data"]
    assert rows[0]["plays"] == 3 and rows[0]["last_played"] > 1e9 and rows[0]["added"] > 1e9


def test_the_list_stage_can_keep_repeats(lib: MusicConfig) -> None:
    write(lib, "Mix", B, A, C, A)
    assert titles(lib, "list Mix | sort title") == ["One", "Three", "Two"]
    assert titles(lib, "list --repeats Mix | sort title") == ["One", "One", "Three", "Two"]
    (lib.tracks_dir / C).unlink()
    assert titles(lib, "list --repeats -- Mix") == ["Two", "One", "One"]


def test_playing_begins_with_the_song_where_the_list_has_changed(
    lib: MusicConfig, monkeypatch: pytest.MonkeyPatch, cli: Cli
) -> None:
    started: list[Place] = []

    def start(_app: object, _args: object, place: Place) -> tuple[str, int]:
        started.append(place)
        return "mpv", 0

    monkeypatch.setattr("musicctl.query.actions.choose_player", lambda *_: "mpv")
    monkeypatch.setattr("musicctl.query.playing.start", start)
    write(lib, "Mix", B, A, C, A)
    for options in (
        "--start 4",
        f'--start 4 --song "{A}"',
        f'--start 1 --song "{A}"',
        f'--start 3 --song "{B}"',
    ):
        titles(lib, f"list --repeats Mix | play --background {options}")
    assert cli("play", "Mix", "--background", "--song", A) == 0
    assert [place.position for place in started] == [4, 4, 2, 1, 2]
    titles(lib, f'list --repeats Mix | play --background --shuffle --start 4 --song "{C}"')
    shuffled = started[-1]
    assert shuffled.songs[shuffled.position - 1].file == C and len(shuffled.songs) == 4
    for wrong in ('--song "x.mp3"', f'--next --song "{A}"', f'--queue --song "{A}"'):
        with pytest.raises(UsageError, match=r"does not have the song|take no --start"):
            titles(lib, f"list Mix | play --background {wrong}")


def test_a_playlist_is_sorted_for_good_and_back(lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    write(lib, "Mix", B, "Gone.mp3", A, C, A)
    pin_track(lib.state_dir, "Mix", C, C[:-4], 1)
    data = call(lib, capsys, "playlist", "sort", "Mix", "title")["data"]
    assert data == {"playlist": "Mix", "sorted": "title"}

    def order() -> list[str]:
        return [row["file"] for row in call(lib, capsys, "list", "Mix")["data"]]

    assert order() == [A, A, C, B, "Gone.mp3"]
    assert load_manifest(lib.state_dir)["Mix"][0]["position"] == 3, "a sync puts it there again"
    call(lib, capsys, "undo", "Mix")
    assert order() == [B, "Gone.mp3", A, C, A]
    call(lib, capsys, "playlist", "sort", "Mix", "plays", "--reverse")
    assert order() == [C, B, A, A, "Gone.mp3"]
    for wrong in (["sort", "Mix"], ["sort", "Mix", "loudness"], ["drop", "Mix", "1", "--reverse"]):
        call(lib, capsys, "playlist", *wrong, code=2)
    assert D not in order()

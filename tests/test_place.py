"""Orders of songs, and what a change makes of a list: pure functions."""

from __future__ import annotations

import dataclasses
import random
import threading
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tarab.core.models import PlaylistEntry
from tarab.errors import UsageError
from tarab.platform.files import replace
from tarab.services import last_played
from tarab.services import place as p
from tarab.services.place import Place, Shuffle, Song, Source
from tarab.services.shuffle import plain, smart
from tarab.smart.context import Candidate
from tarab.smart.tags import Tags

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def entries(names: str) -> list[PlaylistEntry]:
    return [PlaylistEntry(60, name, f"/x/{name}.mp3") for name in names]


def backwards(mode: Shuffle, songs: Sequence[Song]) -> list[int]:
    return [*range(len(songs))][::-1]


def names(place: Place) -> str:
    """The labels; the current one in capitals."""
    return "".join(s.label.upper() if s == place.current else s.label for s in place.songs)


def begin(songs: str, start: int | None = None, mode: Shuffle = "off") -> Place:
    return p.begin(entries(songs), start, mode, backwards)


def test_shuffle_goes_around_the_current_song_and_back() -> None:
    place = begin("abcde", 3)
    mixed = p.arranged(place, "on", backwards)
    assert names(mixed) == "Cedba"
    assert names(p.arranged(mixed, "off", backwards)) == "abCde"
    assert names(begin("abcde", 3, "smart")) == "Cedba" and names(begin("abc", None, "on")) == "Cba"
    assert names(p.arranged(begin("a"), "on", backwards)) == "A"


@pytest.mark.parametrize("is_added", [True, False])
def test_a_song_that_stays_after_an_undo_is_not_lost_by_shuffle(is_added: bool) -> None:
    before = begin("abc")
    extra = Song(9, "/x/n.mp3", "n")
    grown = {"added": {9: "next"}} if is_added else {"order": (1, 9, 2, 3)}
    playing = dataclasses.replace(
        before, songs=(before.songs[0], extra, *before.songs[1:]), position=2, **grown
    )
    after = p.restored(playing, before)
    assert names(after) == "aNbc"
    later = dataclasses.replace(after, position=3)
    mixed = p.arranged(later, "on", backwards)
    assert sorted(names(mixed).lower()) == ["a", "b", "c", "n"]
    assert names(p.arranged(mixed, "off", backwards)) == "anBc"


def test_the_same_song_twice_goes_by_its_place() -> None:
    place = begin("aba", 3)
    assert place.position == 3
    back = p.arranged(p.arranged(place, "on", backwards), "off", backwards)
    assert back.position == 3 and back.songs == place.songs


def test_the_turn_of_a_song_depends_on_repeat() -> None:
    place = begin("abcd", 3)
    assert place.turns(again=False) == {3: 0, 4: 1}
    assert place.turns(again=True) == {3: 0, 4: 1, 1: 2, 2: 3}


def test_added_songs_come_next_in_every_mode() -> None:
    """When one of them plays, the list goes on after its last song."""
    place = p.insert(begin("abc", 2), entries("x"), "next")
    place = p.insert(place, entries("qr"), "queue")
    assert names(place) == "aBxqrc"
    place = Place(
        tuple(Song(i, s.path, s.label) for i, s in enumerate(place.songs, 10)),
        2,
        order=(10, 11, 15),
        added={12: "next", 13: "queue", 14: "queue"},
    )
    assert names(p.insert(place, entries("yz"), "next")) == "aBxyzqrc"
    mixed = p.arranged(place, "on", backwards)
    assert names(mixed) == "Bxqrca" and names(p.arranged(mixed, "off", backwards)) == "aBxqrc"
    heard = p._put(mixed, mixed.songs)
    heard = p.replace(heard, position=3)
    assert names(p.arranged(heard, "off", backwards)) == "abxQrc"


def test_moving_into_and_out_of_the_queue() -> None:
    place = Place(
        tuple(Song(i, f"/x/{c}", c) for i, c in enumerate("abxqcd", 1)),
        2,
        order=(1, 2, 5, 6),
        added={3: "next", 4: "queue"},
    )
    into = p.move(place, {6}, 4)
    assert (names(into), set(into.added)) == ("aBxdqc", {3, 6, 4})
    out = p.move(place, {3}, 6)
    assert (names(out), set(out.added), out.order) == ("aBqcdx", {4}, (1, 2, 5, 6, 3))
    behind = p.move(place, {6}, 5)
    assert (names(behind), set(behind.added), behind.order) == ("aBxqdc", {3, 4}, (1, 2, 6, 5))
    last = p.move(place, {3}, 4)
    assert (names(last), set(last.added)) == ("aBqxcd", {3, 4})
    assert names(p.move(place, {2}, 6)) == "axqcdB"
    for bad in (0, 7):
        with pytest.raises(UsageError):
            p.move(place, {1}, bad)


@pytest.mark.parametrize(
    ("idents", "position", "songs", "added"),
    [
        ({5, 6}, 3, "aBcdxq", {3, 4, 5, 6}),
        ({5, 6}, 4, "aBxcdq", {3, 4, 5, 6}),
        ({3, 6}, 4, "aBqxdc", {3, 4}),
        ({1, 3}, 5, "Bqcdax", {4}),
        ({1, 6}, 1, "adBxqc", {3, 4}),
        ({2, 3}, 5, "aqcdBx", {3, 4}),
        ({3, 4}, 6, "aBcdxq", set()),
        ({1, 2, 3, 4, 5, 6}, 3, "aBxqcd", {3, 4}),
    ],
)
def test_several_songs_move_together(idents: set[int], position: int, songs: str, added: set[int]) -> None:
    """They keep the order they have, whatever is between them."""
    place = Place(
        tuple(Song(i, f"/x/{c}", c) for i, c in enumerate("abxqcd", 1)),
        2,
        order=(1, 2, 5, 6),
        added={3: "next", 4: "queue"},
    )
    moved = p.move(place, idents, position)
    assert (names(moved), set(moved.added)) == (songs, added)
    assert names(p.restored(moved, place)) == "aBxqcd"


def test_removing_and_undo() -> None:
    """It went on since."""
    place = begin("abcd", 2)
    gone = p.remove(place, {1, 3})
    assert (names(gone), gone.order) == ("Bd", (2, 4))
    with pytest.raises(UsageError):
        p.remove(place, {2})
    assert names(p.clear(place)) == "aB"
    assert names(p.restored(gone, place)) == "aBcd"
    assert names(p.restored(p.replace(gone, position=2), place)) == "abcD"


def tracks(*artists: str, **fields: object) -> list[Candidate]:
    return [Candidate(f"{i}.mp3", "", a, str(i), 0, 0, **fields) for i, a in enumerate(artists)]  # type: ignore[arg-type]


def test_orders_have_all_songs_and_depend_on_the_seed_only() -> None:
    songs = tracks(*"aabbccddeeffgg")
    for draw in (lambda rng: plain(len(songs), rng), lambda rng: smart(songs, NOW, rng)):
        assert sorted(draw(random.Random(1))) == [*range(len(songs))]
        assert draw(random.Random(1)) == draw(random.Random(1)) != draw(random.Random(2))


def test_an_artist_and_an_album_are_kept_apart() -> None:
    """Songs of one artist are apart while there are others."""
    for seed in range(50):
        songs = tracks(*"aaaaa" + "bbbbcccdde" + "fghijk")
        order = [songs[i].artist for i in smart(songs, NOW, random.Random(seed))]
        assert all(len(set(order[i : i + 4])) == 4 for i in range(len(order) - 3)), order
    assert sorted(smart(tracks(*"aaaa"), NOW, random.Random(1))) == [0, 1, 2, 3]
    assert (
        len(smart(tracks("", "", "", ""), NOW, random.Random(1))) == 4
        and smart([], NOW, random.Random()) == []
    )
    album = [Candidate("", "", a, "", 0, 0, Tags(album="X" if a in "ab" else "")) for a in "abcd"]
    for seed in range(20):
        order = "".join(album[i].artist for i in smart(album, NOW, random.Random(seed)))
        assert not {"ab", "ba"} & {order[:2], order[1:3]}


def test_what_was_just_heard_comes_later_and_favourites_earlier() -> None:
    songs = tracks(*"abcdefghij")
    songs[0].last_played = NOW - timedelta(hours=2)
    songs[1].plays, songs[1].last_played = 50, NOW - timedelta(days=90)
    places: Counter[int] = Counter()
    for seed in range(400):
        for place, i in enumerate(smart(songs, NOW, random.Random(seed))):
            places[i] += place
    average = {i: total / 400 for i, total in places.items()}
    assert average[1] < 3.5 < 6 < average[0]


@pytest.mark.parametrize("text", ["", "gym", "playlist", "playlist:", "library:x", ":x", "Playlist:x"])
def test_a_source_needs_a_known_kind_and_a_name(text: str) -> None:
    with pytest.raises(UsageError, match="A source is"):
        Source.parse(text)


@pytest.mark.parametrize(
    "text",
    [
        "library",
        "query",
        "query:late",
        "playlist:a:b",
        "artist:فيروز",
        "album:X",
        "album:a?b?artist=C:D",
        "album:X?artist=",
    ],
)
def test_a_source_is_written_as_it_is_read(text: str) -> None:
    assert str(Source.parse(text)) == text


def test_the_artist_of_an_album_stays_with_the_list() -> None:
    source = Source.parse("album:Harbour?artist=Juno")
    assert source == Source("album", "Harbour", "Juno")
    assert last_played.source_of(asdict(source)) == source
    assert last_played.source_of({"kind": "album", "name": "Harbour"}) == Source("album", "Harbour")


def test_a_list_that_an_older_tarab_saved_has_its_source() -> None:
    assert last_played.source_of("Mix") == Source("playlist", "Mix")
    assert last_played.source_of("") is last_played.source_of({"kind": "radio", "name": "x"}) is None


@pytest.mark.parametrize("text", ['{"text": "", "position": 3, "seconds": 1.5}', "[]", "{", '{"songs": []}'])
def test_a_place_of_another_version_is_nobodys_problem(
    tmp_path: Path, text: str, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / last_played.FILENAME).write_text(text)
    assert last_played.resumable(tmp_path) is None
    assert not [r for r in caplog.records if r.levelname != "INFO"], "the window would show it as an error"


def test_a_place_that_mpv_was_about_to_rename_counts_while_there_is_no_other(tmp_path: Path) -> None:
    def place(second: float) -> str:
        return last_played.dumps(Place((Song(1, "/a.mp3", "A", 5),), seconds=second))

    def seconds() -> float | None:
        found = last_played._load(tmp_path)
        return found.seconds if found else None

    saved = tmp_path / last_played.FILENAME
    unfinished = tmp_path / (last_played.FILENAME + last_played.UNFINISHED)
    assert seconds() is None
    unfinished.write_text(place(40)[:-9])
    assert seconds() is None
    unfinished.write_text(place(40))
    assert seconds() == 40
    saved.write_text(place(50))
    assert seconds() == 50


def test_a_place_that_mpv_renames_meanwhile_is_found(tmp_path: Path) -> None:
    saved = tmp_path / last_played.FILENAME
    unfinished = tmp_path / (last_played.FILENAME + last_played.UNFINISHED)
    text = last_played.dumps(Place((Song(1, "/a.mp3", "A", 5),)))
    unfinished.write_text(text[:9])

    def finish() -> None:
        unfinished.write_text(text)
        replace(unfinished, saved)

    timer = threading.Timer(0.05, finish)
    timer.start()
    assert last_played._load(tmp_path) is not None
    timer.join()

"""Bringing back a day exactly: `undo --batch`, and what the activity log says of songs that went."""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from musicctl.core.activity import FILENAME, ActivityLog
from musicctl.events import activity_changes
from musicctl.ops import trash
from musicctl.services import daily_runs
from tests.test_daily import radio, run, store  # noqa: F401
from tests.test_daily_going import EMBER, HARBOUR, LYRICS, MONDAY, NEW, OLD, TIDE, PowerCutError, Week, week  # noqa: F401

DAY = "Recommendations 2026-12-21"


@pytest.fixture
def gone(week: Week, capsys: pytest.CaptureFixture[str]) -> Week:  # noqa: F811
    """Its Monday was replaced by the next one."""
    week.first()
    assert week.next("-q") == 0
    capsys.readouterr()
    return week


def answer(week: Week, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, Any]:  # noqa: F811
    capsys.readouterr()
    code = run(week.sandbox, "--json", *argv)
    return code, json.loads(capsys.readouterr().out)["data"]


def rows(week: Week, capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:  # noqa: F811
    """The songs that went, newest first."""
    _, entries = answer(week, capsys, "activity")
    return [row for entry in entries for row in entry["removed"]]


def songs(week: Week, name: str) -> list[str]:  # noqa: F811
    return [entry.filename for entry in week.store.load(name)]


def everything(week: Week) -> dict[str, bytes]:  # noqa: F811
    """All files, except the log of what was tried."""
    return {
        str(path): path.read_bytes()
        for path in week.sandbox.rglob("*")
        if path.is_file() and path.name not in (FILENAME, "library.lock")
    }


def test_the_day_comes_back_beside_the_new_one(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    assert (row["playlist"], set(row["songs"]), row["state"]) == (MONDAY, OLD, "trash")
    code, data = answer(gone, capsys, "undo", "--batch", row["batch"])
    assert code == 0 and data == {
        "playlist": DAY,
        "tracks": 3,
        "songs_back": [TIDE, HARBOUR, EMBER],
        "taken": [],
        "whole": True,
    }
    assert songs(gone, DAY) == [TIDE, HARBOUR, EMBER] and set(gone.listed) == NEW
    assert gone.files == OLD | NEW | {LYRICS} and not gone.trashed
    assert [row["state"] for row in rows(gone, capsys)] == ["back"]


def test_a_week_later_it_is_still_the_same_day(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    gone.play("Alpha", "One")
    gone.radio.now += timedelta(days=7)
    gone.radio.songs = ["Moss"]
    assert gone.make("-q") == 0
    newer, older = rows(gone, capsys)
    assert older["batch"] == row["batch"] and newer["batch"] != row["batch"]
    listed = gone.listed
    assert answer(gone, capsys, "undo", "--batch", row["batch"])[1]["playlist"] == DAY
    assert set(songs(gone, DAY)) == OLD and gone.listed == listed
    assert [row["state"] for row in rows(gone, capsys)] == ["trash", "back"]


def test_a_second_time_changes_nothing(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    assert answer(gone, capsys, "undo", "--batch", row["batch"])[0] == 0
    before = everything(gone)
    assert run(gone.sandbox, "undo", "--batch", row["batch"]) == 2
    assert "in the library again already" in capsys.readouterr().err
    assert everything(gone) == before


def test_a_playlist_that_was_changed_since_stays_as_it_is(
    gone: Week, capsys: pytest.CaptureFixture[str]
) -> None:
    [row] = rows(gone, capsys)
    assert run(gone.sandbox, "-q", "remove", MONDAY, "Dune") == 0
    assert run(gone.sandbox, "-q", "add", "Alpha - One", "-p", MONDAY) == 0
    listed = gone.listed
    assert answer(gone, capsys, "undo", "--batch", row["batch"])[0] == 0
    assert gone.listed == listed and set(songs(gone, DAY)) == OLD


def test_after_the_trash_was_emptied_it_is_gone(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    [batch] = trash.batches(gone.cfg.state_dir)
    trash.empty(batch)
    assert [row["state"] for row in rows(gone, capsys)] == ["gone"]
    before = everything(gone)
    assert run(gone.sandbox, "-q", "undo", "--batch", row["batch"]) == 2 and everything(gone) == before
    assert "deleted from the trash for good" in capsys.readouterr().err
    assert run(gone.sandbox, "activity") == 0
    text = capsys.readouterr().out
    assert "deleted for good" in text and "--batch" not in text


def test_songs_of_the_day_that_the_library_had_before_are_in_the_list(
    week: Week,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    week.first()
    assert run(week.sandbox, "-q", "add", "Alpha - One", "-p", MONDAY) == 0
    listed = week.listed
    assert week.next("-q") == 0
    [row] = rows(week, capsys)
    assert "Alpha - One.mp3" not in row["songs"]
    assert answer(week, capsys, "undo", "--batch", row["batch"])[1]["tracks"] == 4
    assert songs(week, DAY) == listed


def test_a_batch_of_an_older_musicctl_gives_its_songs(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [batch] = trash.batches(gone.cfg.state_dir)
    path = batch.folder / trash.CONTENTS
    told = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(
        json.dumps({k: told[k] for k in ("reason", "songs", "files", "playlist")}), encoding="utf-8"
    )
    _, data = answer(gone, capsys, "undo", "--batch", batch.id)
    assert data["whole"] is False and songs(gone, data["playlist"]) == [TIDE, HARBOUR, EMBER]
    assert data["playlist"] == f"Recommendations {batch.at.astimezone().date()}"


def test_a_row_of_an_older_musicctl_has_no_way_back(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    log = gone.cfg.state_dir / FILENAME
    [row] = rows(gone, capsys)
    log.write_text(
        log.read_text(encoding="utf-8").replace(f', "batch": "{row["batch"]}"', ""), encoding="utf-8"
    )
    [old] = rows(gone, capsys)
    assert (old["batch"], old["state"]) == ("", "")
    assert run(gone.sandbox, "activity") == 0
    assert "bring them back" not in capsys.readouterr().out


def test_a_song_whose_name_is_taken_stays_in_the_trash(
    gone: Week, capsys: pytest.CaptureFixture[str]
) -> None:
    [row] = rows(gone, capsys)
    (gone.cfg.tracks_dir / TIDE).write_bytes(b"another song")
    _, data = answer(gone, capsys, "undo", "--batch", row["batch"])
    assert data["taken"] == [TIDE] and data["songs_back"] == [HARBOUR, EMBER]
    assert songs(gone, DAY) == [HARBOUR, EMBER]
    assert (gone.cfg.tracks_dir / TIDE).read_bytes() == b"another song" and TIDE in gone.trashed
    assert [row["state"] for row in rows(gone, capsys)] == ["back"]
    assert run(gone.sandbox, "-q", "undo", "--batch", row["batch"]) == 2
    assert not gone.store.exists(f"{DAY} (2)")


def test_a_name_that_is_taken_gets_a_number(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    assert run(gone.sandbox, "-q", "playlist", "create", DAY) == 0
    assert answer(gone, capsys, "undo", "--batch", row["batch"])[1]["playlist"] == f"{DAY} (2)"
    assert songs(gone, DAY) == []


@pytest.mark.parametrize("step", ["give_to_library", "move_back", "save", "close"])
def test_what_broke_off_is_finished_in_the_same_playlist(
    gone: Week, step: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    [row] = rows(gone, capsys)
    owner: Any = {"give_to_library": daily_runs, "save": type(gone.store)}.get(step, trash)
    work = getattr(owner, step)

    def cut(*args: Any, **options: Any) -> None:
        work(*args, **options)
        raise PowerCutError

    with monkeypatch.context() as patch, pytest.raises(PowerCutError):
        patch.setattr(owner, step, cut)
        run(gone.sandbox, "-q", "undo", "--batch", row["batch"])
    done = step == "close"
    assert [row["state"] for row in rows(gone, capsys)] == ["back" if done else "trash"]
    assert run(gone.sandbox, "-q", "undo", "--batch", row["batch"]) == (2 if done else 0)
    assert set(songs(gone, DAY)) == OLD and not gone.store.exists(f"{DAY} (2)")


def test_what_came_back_stays_when_its_playlist_goes(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    assert answer(gone, capsys, "undo", "--batch", row["batch"])[0] == 0
    assert run(gone.sandbox, "-q", "playlist", "delete", DAY) == 0
    gone.next("-q")
    assert gone.files >= OLD


def test_a_dry_run_says_the_same_and_changes_nothing(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    before = everything(gone)
    planned = answer(gone, capsys, "-n", "undo", "--batch", row["batch"])
    assert everything(gone) == before
    assert planned == answer(gone, capsys, "undo", "--batch", row["batch"])


@pytest.mark.parametrize("wanted", ["", "..", "../trash", "20200101", "."])
def test_an_id_that_is_none_is_refused(gone: Week, wanted: str, capsys: pytest.CaptureFixture[str]) -> None:
    before = everything(gone)
    assert run(gone.sandbox, "-q", "undo", "--batch", wanted) == 2 and everything(gone) == before
    assert "no songs with the ID" in capsys.readouterr().err


def test_doubles_do_not_come_back_as_a_day(gone: Week) -> None:
    batch, _ = trash.discard(gone.cfg.state_dir, gone.cfg.tracks_dir, ["New - Dune.mp3"], "duplicates")
    assert run(gone.sandbox, "-q", "undo", "--batch", batch.id) == 2 and batch.folder.is_dir()


@pytest.mark.parametrize("more", [[MONDAY], ["--list"], [MONDAY, "--to", "x"]])
def test_a_batch_goes_alone(gone: Week, more: list[str]) -> None:
    [batch] = trash.batches(gone.cfg.state_dir)
    assert run(gone.sandbox, "-q", "undo", "--batch", batch.id, *more) == 2 and gone.trashed


def test_a_list_that_cannot_be_read_says_nothing(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [batch] = trash.batches(gone.cfg.state_dir)
    (batch.folder / trash.CONTENTS).write_text("{", encoding="utf-8")
    assert [row["state"] for row in rows(gone, capsys)] == [""]


def test_a_taken_name_also_ends_what_had_broken_off(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [batch] = trash.batches(gone.cfg.state_dir)
    trash.write_list(replace(batch, into=DAY))
    (gone.cfg.tracks_dir / TIDE).write_bytes(b"another song")
    assert answer(gone, capsys, "undo", "--batch", batch.id)[1]["taken"] == [TIDE]
    assert [row["state"] for row in rows(gone, capsys)] == ["back"]


def test_a_day_for_which_there_is_no_room_comes_back_whole(
    week: Week,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    week.first('daily_after = "delete"', "daily_keep = 1")
    assert run(week.sandbox, "-q", "add", "Alpha - One", "-p", MONDAY) == 0
    listed = week.listed
    week.tomorrow()
    assert not week.store.exists(MONDAY)
    [row] = rows(week, capsys)
    assert answer(week, capsys, "undo", "--batch", row["batch"])[1]["whole"]
    assert songs(week, DAY) == listed


def test_the_event_has_the_state_too(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    log = ActivityLog(gone.cfg.state_dir)
    changes = activity_changes(lambda: gone.cfg, threading.Event())
    entry = log.start("terminal", "recommend --daily", "Made the daily recommendations")
    told = {name: value for name, value in row.items() if name != "state"}
    log.finish(replace(entry, removed=[told]), "done", 1.0, None, None)
    assert next(changes)["entry"]["removed"] == [row]


def test_the_line_in_the_terminal_names_the_batch(gone: Week, capsys: pytest.CaptureFixture[str]) -> None:
    [row] = rows(gone, capsys)
    assert run(gone.sandbox, "activity") == 0
    assert f"musicctl undo --batch {row['batch']}" in capsys.readouterr().out

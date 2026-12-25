"""What becomes of the songs of a daily playlist: the whole way, with real files. No network, no player."""

from __future__ import annotations

import errno
import json
from collections.abc import Callable, Collection, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.manifest import pin_track
from musicctl.core.merged import record_merged
from musicctl.core.models import TrackResult
from musicctl.core.stamps import FORMAT
from musicctl.core.store import PlaylistStore
from musicctl.errors import MusicctlError
from musicctl.history import Play
from musicctl.history.cliamp import CLIAMP
from musicctl.history.mpris import MPRIS
from musicctl.ops import day_facts, days, tracks, trash
from musicctl.ops.trash import batches
from musicctl.services import daily_runs, queue
from musicctl.services.control import Status
from musicctl.services.timers import TimerStatus
from musicctl.settings import choices
from musicctl.settings.describe import describe
from musicctl.settings.table import find
from musicctl.ui import prompt
from tests.test_daily import Radio, radio, run, store  # noqa: F401
from tests.test_sync_engine import FakeSource, remote
from tests.test_sync_engine import run as sync

MONDAY = "Monday Recommendation"
TIDE, HARBOUR, EMBER = "New - Tide.mp3", "New - Harbour.mp3", "New - Ember.mp3"
LYRICS = "New - Tide.lrc"


class PowerCutError(BaseException):
    """The computer is off: nobody can handle it."""


class Week:
    """A Monday with three songs; `next` makes the one a week later, with others."""

    def __init__(self, sandbox: Path, cfg: MusicConfig, library: PlaylistStore, music: Radio) -> None:
        self.sandbox, self.cfg, self.store, self.radio = sandbox, cfg, library, music
        music.songs = ["Tide", "Harbour", "Ember"]

    def set(self, *lines: str) -> None:
        text = (self.sandbox / "config.toml").read_text(encoding="utf-8").partition("\n[recommend]")[0]
        (self.sandbox / "config.toml").write_text(
            "\n".join([text, "[recommend]", *lines, ""]), encoding="utf-8"
        )

    def make(self, *general: str, more: Sequence[str] = ()) -> int:
        return run(self.sandbox, *general, "recommend", "--daily", *more)

    def first(self, *lines: str, counted: bool = True) -> None:
        self.set(*(lines or ('daily_after = "delete"',)))
        assert self.make("-q", more=("--include-known",)) == 0
        (self.cfg.tracks_dir / LYRICS).write_text("[00:01.00]la", encoding="utf-8")
        if counted:
            self.play("Alpha", "One")

    def play(self, artist: str, title: str) -> None:
        path = str(self.cfg.tracks_dir / f"{artist} - {title}.mp3")
        MPRIS.record(self.cfg, Play(self.radio.now.astimezone(), artist, title, path, 200, "mpv"))

    def next(self, *more: str) -> int:
        self.radio.now += timedelta(days=7)
        self.radio.songs = ["Dune", "Fern"]
        return self.make(*more)

    def undo(self) -> int:
        return run(self.sandbox, "-q", "undo", MONDAY)

    def tomorrow(self) -> None:
        self.radio.now += timedelta(days=1)
        self.radio.songs = [f"Moss {self.radio.now:%d}"]
        assert self.make("-q") == 0

    @property
    def pending(self) -> set[str]:
        return {file for day in daily_runs.read(self.cfg.state_dir).undecided for file in day.files}

    @property
    def files(self) -> set[str]:
        return {path.name for path in self.cfg.tracks_dir.iterdir() if path.name.startswith("New")}

    @property
    def listed(self) -> list[str]:
        return [entry.filename for entry in self.store.load(MONDAY)]

    @property
    def trashed(self) -> set[str]:
        return {
            file.name
            for batch in batches(self.cfg.state_dir)
            for file in batch.folder.iterdir()
            if file.name != trash.CONTENTS
        }


@pytest.fixture
def week(
    sandbox: Path,
    cfg: MusicConfig,
    store: PlaylistStore,  # noqa: F811
    radio: Radio,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> Week:
    monkeypatch.setattr(queue, "on_bus", lambda *args: [])
    return Week(sandbox, cfg, store, radio)


OLD, NEW = {TIDE, HARBOUR, EMBER}, {"New - Dune.mp3", "New - Fern.mp3"}


@pytest.mark.parametrize("lines", [["daily_size = 20"], ['daily_after = "keep"']])
def test_nothing_goes_unless_it_is_chosen(week: Week, lines: list[str]) -> None:
    week.first(*lines)
    assert week.next("-q") == 0
    assert week.files == OLD | NEW | {LYRICS} and not week.trashed


def test_the_songs_go_with_their_day_and_undo_brings_all_back(
    week: Week, capsys: pytest.CaptureFixture[str]
) -> None:
    week.first()
    assert not week.trashed
    capsys.readouterr()
    assert week.next("--json") == 0
    answer = json.loads(capsys.readouterr().out)["data"]
    [batch] = batches(week.cfg.state_dir)
    assert answer["removed"] == [
        {"playlist": MONDAY, "songs": [TIDE, HARBOUR, EMBER], "stays": {}, "batch": batch.id}
    ]
    assert week.files == NEW and week.trashed == OLD | {LYRICS} and set(week.listed) == NEW
    assert run(week.sandbox, "--json", "undo", MONDAY) == 0
    assert json.loads(capsys.readouterr().out)["data"]["songs_back"] == [TIDE, HARBOUR, EMBER]
    assert set(week.listed) == OLD and week.files == OLD | NEW | {LYRICS} and not week.trashed


def test_what_undo_brought_back_never_goes_again(week: Week) -> None:
    week.first()
    assert week.next("-q") == 0 and week.undo() == 0
    week.play("Alpha", "One")
    week.radio.songs = ["Moss"]
    week.radio.now += timedelta(days=7)
    assert week.make("-q") == 0
    assert week.files >= OLD and week.trashed == NEW


def test_undo_of_another_playlist_brings_back_only_its_song(week: Week) -> None:
    week.first()
    song = str(week.cfg.tracks_dir / TIDE)
    assert run(week.sandbox, "-q", "add", song, "-p", "Gym", "--no-refresh") == 0
    assert run(week.sandbox, "-q", "remove", TIDE, "-p", "Gym", "--no-refresh") == 0
    assert week.next("-q") == 0 and TIDE in week.trashed
    assert run(week.sandbox, "-q", "undo", "Gym", "--no-refresh") == 0
    assert week.files == NEW | {TIDE, LYRICS} and week.trashed == {HARBOUR, EMBER}
    assert TIDE in daily_runs.read(week.cfg.state_dir).spared
    assert week.undo() == 0
    assert week.files == OLD | NEW | {LYRICS} and not week.trashed


def test_an_earlier_version_brings_the_songs_back_too(week: Week) -> None:
    week.first()
    assert week.next("-q") == 0
    version = [path.stem for path in sorted((week.cfg.state_dir / "snapshots" / MONDAY).glob("*.m3u8"))][-1]
    assert run(week.sandbox, "-q", "undo", MONDAY, "--to", version) == 0
    assert set(week.listed) == OLD and week.files >= OLD


def test_days_beyond_those_that_may_stay_go_too(week: Week) -> None:
    week.first('daily_after = "delete"', "daily_keep = 1")
    week.radio.now += timedelta(days=1)
    week.radio.songs = ["Dune", "Fern"]
    assert week.make("-q") == 0
    assert not week.store.exists(MONDAY) and week.files == NEW
    assert week.undo() == 0
    assert set(week.listed) == OLD and week.files == OLD | NEW | {LYRICS}


def test_songs_of_an_old_day_that_came_back_stay_when_it_goes_again(week: Week) -> None:
    week.first('daily_after = "delete"', "daily_keep = 1")
    for song in ("Dune", "Fern"):
        week.radio.now += timedelta(days=1)
        week.radio.songs = [song]
        assert week.make("-q") == 0
        assert not week.store.exists(MONDAY)
        assert (week.files >= OLD) is (song == "Fern")
        assert week.undo() == 0 and set(week.listed) == OLD


def test_a_song_that_is_in_the_new_list_stays(week: Week) -> None:
    week.first()
    week.radio.now += timedelta(days=14)
    week.radio.songs = ["Dune", "Tide"]
    assert week.make("-q", more=("--include-known",)) == 0
    assert TIDE in week.files and TIDE in week.listed and week.trashed == {HARBOUR, EMBER}


def test_a_failed_run_removes_nothing(week: Week) -> None:
    week.first()
    week.radio.offline = True
    assert week.next("-q") == 1
    assert week.files == OLD | {LYRICS} and set(week.listed) == OLD


def test_making_today_again_removes_nothing_and_knows_all_files(week: Week) -> None:
    week.first()
    week.radio.songs = ["Moss"]
    assert week.make("-q") == 0
    assert week.files >= OLD
    assert week.next("-q") == 0
    assert week.files == NEW


def test_a_day_that_the_user_deleted_or_renamed_is_no_moment(week: Week) -> None:
    week.first()
    assert run(week.sandbox, "-q", "playlist", "delete", MONDAY) == 0
    assert week.next("-q") == 0
    assert week.files >= OLD


@pytest.mark.parametrize("general", [(), ("-n",)], ids=["for real", "dry run"])
@pytest.mark.parametrize(
    "command",
    [("library", "add", "{folder}"), ("library", "add", "{folder}", "--move"), ("import", "{folder}/{file}")],
    ids=["add", "move", "import"],
)
def test_a_song_that_the_user_adds_without_a_playlist_is_theirs(
    week: Week, tmp_path: Path, command: tuple[str, ...], general: tuple[str, ...]
) -> None:
    week.first()
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / TIDE).write_bytes((week.cfg.tracks_dir / TIDE).read_bytes())
    words = [word.format(folder=mine, file=TIDE) for word in command]
    assert run(week.sandbox, "-q", *general, *words) == 0
    assert week.next("-q") == 0
    assert (TIDE in week.files) is (not general) and HARBOUR not in week.files
    assert (TIDE in _pruned(week)) is False


def test_an_undecided_song_that_the_user_adds_is_theirs(week: Week, tmp_path: Path) -> None:
    week.first(counted=False)
    assert week.next("-q") == 0 and week.pending == OLD
    assert run(week.sandbox, "-q", "import", str(week.cfg.tracks_dir / TIDE)) == 0
    assert week.pending == OLD - {TIDE} and daily_runs.read(week.cfg.state_dir).spared == {TIDE}


def test_songs_that_were_brought_back_stay_after_an_older_backup(week: Week) -> None:
    week.first(counted=False)
    assert week.next("-q") == 0 and week.pending == OLD
    archive = week.sandbox / "older.zip"
    assert run(week.sandbox, "-q", "backup", "-o", str(archive)) == 0
    assert run(week.sandbox, "-q", "import", *(str(week.cfg.tracks_dir / file) for file in sorted(OLD))) == 0
    assert run(week.sandbox, "-q", "restore", str(archive)) == 0
    assert not week.pending
    week.set('daily_after = "delete"', 'daily_spare = ["liked"]')
    week.tomorrow()
    assert week.files >= OLD and not week.trashed


def test_other_capitals_are_the_same_song(week: Week) -> None:
    week.first(counted=False)
    assert week.next("-q") == 0
    daily_runs.chosen_by_user(week.cfg.state_dir, [TIDE.upper()])
    assert week.pending == OLD - {TIDE} and TIDE in daily_runs.read(week.cfg.state_dir).spared


def test_adding_other_songs_again_notes_nothing(week: Week) -> None:
    week.first()
    before = (week.cfg.state_dir / daily_runs.FILENAME).read_bytes()
    assert run(week.sandbox, "-q", "import", str(week.cfg.tracks_dir / "Alpha - One.mp3")) == 0
    assert (week.cfg.state_dir / daily_runs.FILENAME).read_bytes() == before


def _there_before(week: Week) -> None:
    (week.cfg.tracks_dir / TIDE).write_bytes(b"mine")


def _nothing(week: Week) -> None:
    pass


def _in_another(week: Week) -> None:
    assert run(week.sandbox, "-q", "add", str(week.cfg.tracks_dir / TIDE), "-p", "Mix") == 0


def _pinned_in_a_deleted_one(week: Week) -> None:
    assert run(week.sandbox, "-q", "add", str(week.cfg.tracks_dir / TIDE), "-p", "Lost") == 0
    week.store.delete("Lost")


def _liked(week: Week) -> None:
    assert run(week.sandbox, "-q", "like", TIDE) == 0


def _played(week: Week) -> None:
    week.play("New", "Tide")


def _better_copy_of_a_double(week: Week) -> None:
    record_merged(week.cfg.state_dir, {"Mine - Tide.mp3": TIDE})


CASES: list[tuple[str, Callable[[Week], None], Callable[[Week], None], str]] = [
    ("downloaded that day", _nothing, _nothing, ""),
    ("there before", _there_before, _nothing, "-"),
    ("another playlist", _nothing, _in_another, "another playlist has it"),
    ("pinned", _nothing, _pinned_in_a_deleted_one, "another playlist has it"),
    ("liked", _nothing, _liked, "another playlist has it"),
    ("played", _nothing, _played, "you listened to it"),
    ("stands for a double", _nothing, _better_copy_of_a_double, "it was there before"),
]


@pytest.mark.parametrize("after", ["keep", "delete"])
@pytest.mark.parametrize(("before", "then", "why"), [case[1:] for case in CASES], ids=[c[0] for c in CASES])
def test_the_table_of_cases(
    week: Week,
    after: str,
    before: Callable[[Week], None],
    then: Callable[[Week], None],
    why: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    before(week)
    week.first(f'daily_after = "{after}"')
    assert set(week.listed) == OLD
    then(week)
    capsys.readouterr()
    assert week.next("--json") == 0
    removed = json.loads(capsys.readouterr().out)["data"]["removed"]
    assert (TIDE in week.files) is (after == "keep" or bool(why))
    assert (HARBOUR in week.files) is (after == "keep")
    if after == "delete" and why not in ("", "-"):
        assert removed[0]["stays"] == {TIDE: why}


def _raises(*args: object) -> Any:
    raise MusicctlError("it does not answer")


@pytest.mark.parametrize(
    "what", ["files_in_players", "used_files", "liked_files", "merged_files", "plays_of"]
)
def test_what_cannot_be_known_keeps_every_song_until_it_is_known(
    week: Week, what: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    week.first()
    with monkeypatch.context() as patched:
        patched.setattr(day_facts, what, _raises)
        assert week.next() == 0
        assert week.files >= OLD and "it does not answer" in capsys.readouterr().err
        assert week.pending == OLD and _pruned(week) == set()
    week.tomorrow()
    assert week.files.isdisjoint(OLD) and not week.pending
    assert week.undo() == 0
    assert set(week.listed) == OLD and week.files >= OLD


def test_a_song_in_the_player_stays(week: Week, monkeypatch: pytest.MonkeyPatch) -> None:
    week.first()
    monkeypatch.setattr(day_facts, "files_in_players", lambda cfg: {TIDE})
    assert week.next("-q") == 0
    assert week.files == NEW | {TIDE, LYRICS}


def test_when_nobody_counted_no_song_goes(week: Week, capsys: pytest.CaptureFixture[str]) -> None:
    week.first(counted=False)
    capsys.readouterr()
    assert week.next("--json") == 0
    [gone] = json.loads(capsys.readouterr().out)["data"]["removed"]
    assert gone["songs"] == [] and gone["stays"] == dict.fromkeys(
        [TIDE, HARBOUR, EMBER], "nobody counted what you listen to"
    )
    assert week.files >= OLD and week.pending == OLD
    assert not daily_runs.read(week.cfg.state_dir).spared and _pruned(week) == set()


def test_counting_that_begins_later_tells_nothing_about_the_time_before(week: Week) -> None:
    week.first(counted=False)
    assert week.next("-q") == 0
    week.radio.now += timedelta(days=1)
    week.play("Alpha", "One")
    week.tomorrow()
    week.tomorrow()
    assert week.files >= OLD and week.pending == OLD


def test_plays_from_before_the_day_do_not_count_as_counting(week: Week) -> None:
    week.radio.now -= timedelta(days=1)
    week.play("Alpha", "One")
    week.radio.now += timedelta(days=1)
    week.first(counted=False)
    assert week.next("-q") == 0
    assert week.files >= OLD


def test_uncounted_songs_go_when_plays_spare_nothing(week: Week) -> None:
    week.first('daily_after = "delete"', 'daily_spare = ["liked"]', counted=False)
    assert week.next("-q") == 0
    assert week.files == NEW


def test_undecided_songs_that_undo_lists_again_are_the_users(week: Week) -> None:
    week.first(counted=False)
    assert week.next("-q") == 0 and week.undo() == 0
    assert not week.pending and daily_runs.read(week.cfg.state_dir).spared >= OLD


def test_an_undecided_song_that_got_a_playlist_is_not_asked_about_again(
    week: Week, monkeypatch: pytest.MonkeyPatch
) -> None:
    week.first()
    with monkeypatch.context() as patched:
        patched.setattr(day_facts, "files_in_players", _raises)
        assert week.next("-q") == 0
    _in_another(week)
    week.tomorrow()
    assert TIDE in week.files and HARBOUR not in week.files and not week.pending


def test_undecided_songs_wait_while_nothing_is_to_be_deleted(week: Week) -> None:
    week.first(counted=False)
    assert week.next("-q") == 0
    week.set('daily_after = "keep"')
    week.tomorrow()
    assert week.pending == OLD


def test_listened_songs_go_when_that_does_not_spare(week: Week) -> None:
    week.first('daily_after = "delete"', "daily_spare = []")
    _played(week)
    assert week.next("-q") == 0
    assert TIDE not in week.files


def test_days_from_before_it_was_chosen_stay_unless_included(week: Week) -> None:
    week.first('daily_after = "keep"')
    assert run(week.sandbox, "-q", "recommend", "days", "--include-earlier") == 2
    week.set('daily_after = "delete"')
    assert week.next("-q") == 0
    assert week.files >= OLD


def test_days_from_before_can_be_included(week: Week, capsys: pytest.CaptureFixture[str]) -> None:
    week.first('daily_after = "keep"')
    week.set('daily_after = "delete"')
    capsys.readouterr()
    assert run(week.sandbox, "--json", "recommend", "days", "--include-earlier") == 0
    assert json.loads(capsys.readouterr().out)["data"] == {"included": [MONDAY], "unknown": []}
    assert week.next("-q") == 0
    assert week.files == NEW


def test_the_file_of_an_older_musicctl(week: Week, capsys: pytest.CaptureFixture[str]) -> None:
    week.first()
    file = week.cfg.state_dir / daily_runs.FILENAME
    [row] = json.loads(file.read_text(encoding="utf-8"))["runs"]
    old = {name: row[name] for name in ("name", "made_on", "seeds", "reason", "songs")}
    file.write_text(json.dumps([old]), encoding="utf-8")
    capsys.readouterr()
    assert run(week.sandbox, "--json", "recommend", "days", "--include-earlier") == 0
    assert json.loads(capsys.readouterr().out)["data"] == {"included": [], "unknown": [MONDAY]}
    assert week.next("-q") == 0
    assert week.files >= OLD


def test_a_file_that_cannot_be_read_is_left_as_it_is(week: Week, capsys: pytest.CaptureFixture[str]) -> None:
    week.first()
    file = week.cfg.state_dir / daily_runs.FILENAME
    file.write_text("{", encoding="utf-8")
    assert week.next() == 0
    assert week.files >= OLD | NEW and file.read_text(encoding="utf-8") == "{"
    assert "cannot read how the daily playlists were made" in capsys.readouterr().err


def test_nothing_goes_when_it_cannot_be_noted(week: Week, monkeypatch: pytest.MonkeyPatch) -> None:
    week.first()
    full = OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as patched:
        patched.setattr(daily_runs, "atomic_write_text", _cut(print, 0, full))
        assert week.next("-q") == 0
    assert week.files >= OLD and not week.trashed


@pytest.mark.parametrize("after", [0, 1])
def test_no_list_names_a_song_that_is_gone(week: Week, after: int, monkeypatch: pytest.MonkeyPatch) -> None:
    week.first('daily_after = "delete"', "daily_keep = 1")
    week.radio.now += timedelta(days=1)
    week.radio.songs = ["Dune"]
    with monkeypatch.context() as patched:
        patched.setattr(trash, "_carry", _cut(trash._carry, after, PowerCutError()))
        with pytest.raises(PowerCutError):
            week.make("-q")
    assert {e.filename for name in week.store.names() for e in week.store.load(name)} <= {
        path.name for path in week.cfg.tracks_dir.iterdir()
    }
    assert week.undo() == 0 and set(week.listed) == OLD and week.files >= OLD


def _cut(work: Callable[..., Any], after: int, error: BaseException) -> Callable[..., Any]:
    left = [after]

    def run(*args: Any, **options: Any) -> Any:
        if left[0] == 0:
            raise error
        left[0] -= 1
        return work(*args, **options)

    return run


BREAKS = [
    ("before anything is noted", daily_runs, "change", 0),
    ("before the playlists go", days, "delete", 0),
    ("before the list of what goes", trash, "write_list", 0),
    ("after the list of what goes", trash, "_carry", 0),
    ("after the first file", trash, "_carry", 1),
    ("after the third", trash, "_carry", 3),
]


@pytest.mark.parametrize(("where", "name", "after"), [b[1:] for b in BREAKS], ids=[b[0] for b in BREAKS])
def test_a_run_that_breaks_off_loses_nothing(
    week: Week, where: Any, name: str, after: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    week.first()
    with monkeypatch.context() as patched:
        patched.setattr(where, name, _cut(getattr(where, name), after, PowerCutError()))
        with pytest.raises(PowerCutError):
            week.next("-q")
    assert week.files | week.trashed == OLD | NEW | {LYRICS}
    assert week.undo() == 0
    assert set(week.listed) == OLD and week.files >= OLD | {LYRICS}


@pytest.mark.parametrize("after", [0, 1])
def test_an_undo_that_breaks_off_can_be_repeated(
    week: Week, after: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    week.first()
    assert week.next("-q") == 0
    with monkeypatch.context() as patched:
        patched.setattr(trash, "_carry", _cut(trash._carry, after, PowerCutError()))
        with pytest.raises(PowerCutError):
            week.undo()
    assert set(week.listed) == NEW and week.files | week.trashed == OLD | NEW | {LYRICS}
    assert week.undo() == 0
    assert set(week.listed) == OLD and week.files >= OLD | {LYRICS}


@pytest.mark.parametrize("what", ["write_list", "_carry"])
def test_a_full_drive_keeps_the_songs(week: Week, what: str, monkeypatch: pytest.MonkeyPatch) -> None:
    week.first()
    full = OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as patched:
        patched.setattr(trash, what, _cut(getattr(trash, what), 0, full))
        assert week.next("-q") == 0
    assert week.files >= OLD and daily_runs.read(week.cfg.state_dir).spared >= OLD
    assert week.undo() == 0 and set(week.listed) == OLD


def test_a_song_that_is_open_elsewhere_stays(week: Week, monkeypatch: pytest.MonkeyPatch) -> None:
    week.first()
    carry = trash._carry

    def busy(source: Path, target: Path) -> None:
        if source.name == HARBOUR:
            raise PermissionError(errno.EACCES, "in use")
        carry(source, target)

    monkeypatch.setattr(trash, "_carry", busy)
    assert week.next("-q") == 0
    assert week.files == NEW | {HARBOUR} and HARBOUR in daily_runs.read(week.cfg.state_dir).spared
    assert week.undo() == 0 and week.files >= OLD


def _pruned(week: Week) -> set[str]:
    before = week.files
    sync(week.cfg, FakeSource([remote("One", "Alpha", "A", 1)]), prune_orphans=True)
    return before - week.files


def test_pruning_leaves_what_a_day_spared(week: Week) -> None:
    week.first()
    _played(week)
    assert week.next("-q") == 0
    assert week.files == NEW | {TIDE, LYRICS} and _pruned(week) == set()


def test_pruning_leaves_what_a_listed_day_downloaded(week: Week) -> None:
    week.first()
    assert run(week.sandbox, "-q", "remove", MONDAY, "Tide") == 0
    assert TIDE not in week.listed and _pruned(week) == set()


def test_pruning_works_as_before_when_songs_are_kept(week: Week) -> None:
    week.first('daily_after = "keep"')
    assert week.next("-q") == 0
    assert _pruned(week) == OLD


def test_pruning_deletes_nothing_when_the_days_cannot_be_read(
    week: Week, capsys: pytest.CaptureFixture[str]
) -> None:
    week.first('daily_after = "keep"')
    assert week.next() == 0
    (week.cfg.state_dir / daily_runs.FILENAME).write_text("{", encoding="utf-8")
    capsys.readouterr()
    assert _pruned(week) == set()
    assert "No song is deleted" in capsys.readouterr().err


def _aged(week: Week, age: int) -> None:
    [folder] = (week.cfg.state_dir / "trash").iterdir()
    folder.rename(folder.with_name((datetime.now(UTC) - timedelta(days=age)).strftime(FORMAT)))


@pytest.mark.parametrize(
    ("age", "after", "there"), [(29, "delete", True), (31, "delete", False), (31, "keep", True)]
)
def test_the_trash_of_days_is_emptied_in_time(week: Week, age: int, after: str, there: bool) -> None:
    week.first()
    assert week.next("-q") == 0
    _aged(week, age)
    week.set(f'daily_after = "{after}"')
    week.radio.songs = ["Moss"]
    week.radio.now += timedelta(days=1)
    assert week.make("-q") == 0
    assert week.trashed.issuperset(OLD) is there


def test_the_trash_of_doubles_is_never_emptied(week: Week) -> None:
    week.first()
    trash.discard(week.cfg.state_dir, week.cfg.tracks_dir, [TIDE], "duplicates")
    _aged(week, 400)
    week.radio.songs = ["Moss"]
    week.radio.now += timedelta(days=1)
    assert week.make("-q") == 0
    assert TIDE in week.trashed


def test_the_log_names_each_song_and_the_way_back(week: Week, capsys: pytest.CaptureFixture[str]) -> None:
    week.first()
    assert week.next("-q") == 0
    capsys.readouterr()
    assert run(week.sandbox, "--json", "activity", "--limit", "1") == 0
    [entry] = json.loads(capsys.readouterr().out)["data"]
    [batch] = batches(week.cfg.state_dir)
    row = {"playlist": MONDAY, "songs": [TIDE, HARBOUR, EMBER], "batch": batch.id, "state": "trash"}
    assert entry["removed"] == [row]
    assert run(week.sandbox, "activity", "--limit", "1") == 0
    text = capsys.readouterr().out
    assert all(name in text for name in (*OLD, "undo", MONDAY))


def test_a_dry_run_shows_what_would_go(
    week: Week, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    week.first()
    _played(week)

    def download(cfg: MusicConfig, artist: str, title: str, **options: Any) -> TrackResult:
        return TrackResult(cfg.tracks_dir / f"{artist} - {title}.mp3", title, 0)

    monkeypatch.setattr(tracks, "resolve_and_download", download)
    before = (week.cfg.state_dir / daily_runs.FILENAME).read_bytes()
    capsys.readouterr()
    assert week.next("--json", "-n") == 0
    answer = json.loads(capsys.readouterr().out)
    [change] = answer["meta"]["would"]
    assert (change["items"], change["deletes"]) == ([HARBOUR, EMBER], True)
    assert answer["data"]["removed"][0]["stays"] == {TIDE: "you listened to it"}
    assert week.files == OLD | {LYRICS} and set(week.listed) == OLD and not week.trashed
    assert (week.cfg.state_dir / daily_runs.FILENAME).read_bytes() == before


@pytest.mark.parametrize("day", [[], ["monday"], [MONDAY]])
def test_a_day_that_is_kept_stays_with_its_songs(
    week: Week, day: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    week.first()
    capsys.readouterr()
    assert run(week.sandbox, "--json", "recommend", "keep", *day) == 0
    answer = json.loads(capsys.readouterr().out)["data"]
    assert answer == {"from": MONDAY, "playlist": "Recommendations 2026-12-21", "tracks": 3}
    downloads = len(week.radio.downloads)
    assert run(week.sandbox, "-q", "recommend", "--daily", "--if-due") == 0
    assert len(week.radio.downloads) == downloads
    assert week.next("-q") == 0
    assert week.files >= OLD and {e.filename for e in week.store.load(answer["playlist"])} == OLD


def test_a_kept_day_whose_name_is_taken_back_is_still_the_users(week: Week) -> None:
    week.first()
    assert run(week.sandbox, "-q", "recommend", "keep", "--as", "Best") == 0
    assert run(week.sandbox, "-q", "undo", "Best") == 0
    assert week.store.exists(MONDAY)
    assert days.let_earlier_go(week.cfg.state_dir, week.store.exists, dry_run=False) == ([], [])
    assert week.next("-q") == 0
    assert week.files >= OLD and daily_runs.read(week.cfg.state_dir).spared >= OLD


def test_what_keep_refuses(week: Week) -> None:
    week.first()
    assert run(week.sandbox, "-q", "recommend", "keep", "Friday") == 2
    assert run(week.sandbox, "-q", "recommend", "keep", "--as", "Mix") == 2
    assert run(week.sandbox, "-q", "recommend", "keep", "Monday", "Friday") == 2
    assert run(week.sandbox, "-q", "recommend", "last", "--as", "Best") == 2
    assert week.store.exists(MONDAY)


def test_only_on_the_chosen_days(week: Week, capsys: pytest.CaptureFixture[str]) -> None:
    week.set('daily_days = ["Tuesday"]')
    assert run(week.sandbox, "recommend", "--daily", "--if-due") == 0
    assert "not chosen" in capsys.readouterr().out and not week.radio.downloads
    week.radio.now += timedelta(days=1)
    assert run(week.sandbox, "-q", "recommend", "--daily", "--if-due") == 0
    assert week.radio.downloads


@pytest.mark.parametrize(
    ("chosen", "seeds", "reason"),
    [
        (["artist:Juno Reed"], {"Juno Reed"}, "Based on Juno Reed"),
        (["genre:jazz", "artist:Mira Vale"], {"jazz", "Mira Vale"}, "Based on Mira Vale and jazz"),
        (["playlist:mix"], {"Alpha - One", "Beta - Two", "Gamma - Three", "Delta - Four"}, "Based on Mix"),
        (["playlist:Gone"], {"Alpha - One", "Beta - Two", "Gamma - Three", "Delta - Four"}, "Based on "),
    ],
)
def test_what_a_day_is_based_on(week: Week, chosen: list[str], seeds: Collection[str], reason: str) -> None:
    week.set(f"daily_from = {json.dumps(chosen)}")
    assert week.make("-q") == 0
    assert set(week.radio.seeds[0]) == seeds
    [made] = daily_runs.read(week.cfg.state_dir).made
    assert made.reason.startswith(reason)


@pytest.mark.parametrize(
    "line",
    [
        'daily_after = "burn"',
        'daily_spare = ["all"]',
        "daily_trash_days = 0",
        'daily_days = ["Someday"]',
        'daily_from = ["moon"]',
        'daily_from = ["artist:"]',
        'daily_from = "played"',
    ],
)
def test_settings_that_mean_nothing(week: Week, line: str) -> None:
    week.set(line)
    assert week.make("-q") != 0 and not week.radio.downloads


@pytest.mark.parametrize(("answer", "code"), [("y", 0), ("", 1)])
def test_deleting_is_asked_once(week: Week, answer: str, code: int, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []
    monkeypatch.setattr(prompt.sys, "stdin", type("Terminal", (), {"isatty": lambda self: True})())
    monkeypatch.setattr("builtins.input", lambda text: (asked.append(text), answer)[1])
    choose = ("-q", "config", "set", "recommend.daily_after")
    assert run(week.sandbox, *choose, "delete") == code
    assert len(asked) == 1 and "deleted for good" in asked[0]
    assert ("delete" in (week.sandbox / "config.toml").read_text(encoding="utf-8")) is (code == 0)
    if code == 0:
        assert run(week.sandbox, *choose, "delete") == 0
        assert run(week.sandbox, *choose, "keep") == 0
        assert len(asked) == 1


def test_plays_of_a_cliamp_that_fails_are_not_known(week: Week, monkeypatch: pytest.MonkeyPatch) -> None:
    week.first()
    monkeypatch.setattr(CLIAMP, "listed", _raises)
    assert week.next("-q") == 0
    assert week.files >= OLD


@pytest.mark.parametrize("state", ["playing", "paused", "stopped"])
def test_a_player_that_does_not_tell_its_list(
    week: Week, state: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Vlc:
        name = "vlc"

        def status(self) -> Status:
            return Status("vlc", state)  # type: ignore[arg-type]

    monkeypatch.setattr(queue, "on_bus", lambda *args: [Vlc()])
    week.first()
    assert week.next("-q") == 0
    assert (week.files >= OLD) is (state != "stopped")


@pytest.mark.parametrize(("on", "action"), [(True, ""), (False, "count_plays"), (None, "")])
def test_the_setting_leads_to_the_counting_while_it_is_off(
    cfg: MusicConfig, on: bool | None, action: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def status(cfg: MusicConfig, name: str) -> TimerStatus:
        return _raises() if on is None else TimerStatus(name, on)

    monkeypatch.setattr(choices.timers, "status", status)
    setting = find("recommend.daily_spare")
    assert setting and describe(setting, "", cfg)["action"] == action


def test_doctor_names_only_songs_that_a_sync_may_delete(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    pin_track(cfg.state_dir, "Deleted", "Alpha - One.mp3", "Alpha - One", 1)
    daily_runs.give_to_library(cfg.state_dir, ["Beta - Two.mp3"])
    capsys.readouterr()
    main(["-c", str(cfg.path), "--json", "doctor", "--only", "orphans"])
    [found] = json.loads(capsys.readouterr().out)["data"]["findings"]
    assert found["message"] == "2 songs in no playlist: Delta - Four.mp3, Gamma - Three.mp3"

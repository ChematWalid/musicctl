"""Changes at one moment, by a clock that stands still or was set back: each keeps a version of its own."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tarab.app import open_app
from tarab.core import stamps
from tarab.core.config import MusicConfig
from tarab.core.manifest import pin_track
from tarab.core.snapshots import KEEP_PER_PLAYLIST, Snapshots
from tests.test_audio_duplicates import save
from tests.test_remote_pull import mix
from tests.test_versions import A, B, C, cli

NOON = datetime(2026, 1, 1, 12, tzinfo=UTC)


class Clock(datetime):
    """Tells `time`, until somebody sets it."""

    time = NOON

    @classmethod
    def now(cls, tz: object = None) -> datetime:
        return cls.time


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> type[Clock]:
    monkeypatch.setattr(Clock, "time", NOON)
    monkeypatch.setattr(stamps, "datetime", Clock)
    return Clock


@pytest.fixture
def snaps(tmp_path: Path) -> Snapshots:
    return Snapshots(tmp_path)


def texts(snaps: Snapshots, playlist: str) -> list[str]:
    return [path.read_text(encoding="utf-8") for path in snaps.list(playlist)]


def pins(snaps: Snapshots, playlist: str) -> list[object]:
    return [(snaps.pins(path) or [{}])[0].get("file") for path in snaps.list(playlist)]


def take(snaps: Snapshots, playlist: str, *names: str) -> None:
    for name in names:
        snaps.take(playlist, name, [{"file": name}])


def test_each_version_stays_with_its_pins(snaps: Snapshots) -> None:
    take(snaps, "Mix", "one", "two", "three")
    assert texts(snaps, "Mix") == pins(snaps, "Mix") == ["one", "two", "three"]


def test_a_clock_that_was_set_back(snaps: Snapshots, clock: type[Clock]) -> None:
    names = [f"{number:02}" for number in range(KEEP_PER_PLAYLIST)]
    take(snaps, "Mix", *names)
    clock.time = NOON - timedelta(days=1)
    take(snaps, "Mix", "newest")
    assert texts(snaps, "Mix") == [*names[1:], "newest"]


def test_a_version_never_fills_a_gap_before_an_older_one(snaps: Snapshots) -> None:
    take(snaps, "Mix", "one", "two", "three")
    snaps.drop(snaps.list("Mix")[1])
    take(snaps, "Mix", "four")
    assert texts(snaps, "Mix") == ["one", "three", "four"]


def test_a_rename_to_a_name_that_has_versions_loses_none(snaps: Snapshots) -> None:
    take(snaps, "Old", "old 1", "old 2", "old 3")
    take(snaps, "New", "new 1", "new 2")
    before = [path.stem for path in snaps.list("New")]
    snaps.rename("Old", "New", "renamed", [{"file": "renamed"}])
    assert sorted(texts(snaps, "New")) == ["new 1", "new 2", "old 1", "old 2", "old 3", "renamed"]
    assert [text for text in texts(snaps, "New") if text.startswith("old")] == ["old 1", "old 2", "old 3"]
    assert texts(snaps, "New")[-1] == "renamed" and pins(snaps, "New") == texts(snaps, "New")
    assert snaps.renamed(snaps.list("New")[-1]) == ("Old", before)
    snaps.rename("New", "Old", "back", [], leave=before)
    assert texts(snaps, "New") == ["new 1", "new 2"]
    assert texts(snaps, "Old") == ["old 1", "old 2", "old 3", "renamed", "back"]


def test_every_change_can_be_undone(cfg: MusicConfig) -> None:
    pin_track(cfg.state_dir, "Mix", A, "One", 1, position="end")
    for files in ([A], [A, B], [C]):
        save(cfg, "Mix", *files)
    for expected in (["Alpha - One", "Beta - Two"], ["Gamma - Three"], ["Alpha - One", "Beta - Two"]):
        assert cli(cfg, "-q", "undo", "Mix") == 0
        assert mix(cfg) == expected


def test_a_rename_to_the_name_of_a_deleted_playlist_can_be_undone(cfg: MusicConfig) -> None:
    for files in ([A], [A, B]):
        save(cfg, "New", *files)
    for files in ([B], [B, C]):
        save(cfg, "Old", *files)
    assert cli(cfg, "-q", "playlist", "delete", "New") == 0
    assert cli(cfg, "-q", "playlist", "rename", "Old", "New") == 0
    assert cli(cfg, "-q", "undo", "New") == 0
    store = open_app(cfg).store
    assert not store.exists("New") and [e.filename for e in store.load("Old")] == [B, C]
    assert cli(cfg, "-q", "undo", "New") == 0
    assert [e.filename for e in store.load("New")] == [A, B]
    snaps = Snapshots(cfg.state_dir)
    told = [snaps.renamed(path) for path in snaps.list("Old")]
    assert [it and it[0] for it in told] == [None, None, "New"]

"""What the server keeps between requests: one change does not make it read everything again."""

from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from musicctl import events
from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.core.models import TrackResult
from musicctl.core.progress import no_progress
from musicctl.core.snapshots import Snapshots
from musicctl.core.store import PlaylistStore
from musicctl.history import HISTORY, Play, journal
from musicctl.ops.edit import add_track
from musicctl.services import covers as cover_module
from musicctl.services.collections import _playlists
from musicctl.services.covers import covers
from musicctl.smart.context import default_history
from musicctl.smart.engine import candidates
from musicctl.smart.rules import SmartRule
from musicctl.smart.warm import WarmContext
from tests.test_covers import JPEG, embed

NOON = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
ONE = "Alpha - One"


def counted[**P, T](monkeypatch: pytest.MonkeyPatch, owner: object, name: str) -> Counter[str]:
    calls: Counter[str] = Counter()
    real: Callable[P, T] = getattr(owner, name)

    def call(*args: P.args, **kwargs: P.kwargs) -> T:
        calls[name] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, name, call)
    return calls


def fill(cfg: MusicConfig, *playlists: str) -> PlaylistStore:
    store = open_app(cfg).store
    for name in playlists:
        add_track(store, name, TrackResult(cfg.tracks_dir / f"{ONE}.mp3", ONE, 100), pin=False)
    return store


def plays(count: int) -> list[Play]:
    return [Play(NOON + timedelta(minutes=i), "Alpha", f"Song {i}") for i in range(count)]


def test_the_names_of_the_playlists_are_listed_as_often_for_many_as_for_one(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = counted(monkeypatch, PlaylistStore, "names")
    looks = []
    for names in (["A"], [f"List {i}" for i in range(12)]):
        context = open_app(cfg).context()
        fill(cfg, *names)
        listed.clear()
        found = _playlists(candidates(SmartRule(""), context, with_tags=True), context)
        looks.append(listed["names"])
    assert len(found) == 13
    assert looks[0] == looks[1]


def test_a_changed_playlist_does_not_make_the_plays_be_read_again(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = default_history(cfg)
    asked: list[int] = []

    class Counting:
        name, local = provider, True

        def configured(self, cfg: MusicConfig) -> bool:
            return True

        def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
            asked.append(1)
            return [Play.from_label(ONE, NOON)]

    monkeypatch.setitem(HISTORY._items, provider, Counting())
    store, warm = fill(cfg, "A"), WarmContext()
    song = f"{ONE}.mp3"
    assert warm.get(cfg, store, no_progress).file_plays(provider, 0)[song].count == 1
    fill(cfg, "B")
    context = warm.get(cfg, store, no_progress)
    assert context.playlists[song] == ["A", "B"]
    assert context.file_plays(provider, 0)[song].count == 1
    assert len(asked) == 1
    (cfg.tracks_dir / song).rename(cfg.tracks_dir / "Else - Where.mp3")
    assert song not in warm.get(cfg, store, no_progress).file_plays(provider, 0)
    monkeypatch.setattr("musicctl.smart.warm.PLAYS_SECONDS", 0.0)
    time.sleep(0.02)
    warm.get(cfg, store, no_progress).file_plays(provider, 0)
    assert len(asked) == 2


def test_only_the_new_lines_of_a_journal_are_parsed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "plays.jsonl"
    journal.append(path, map(journal.row_of, plays(300)))
    parsed = counted(monkeypatch, journal, "_play")
    assert journal.read(path) == plays(300)
    journal.read(path).clear()
    assert journal.read(path) == plays(300)
    assert parsed["_play"] == 300
    journal.append(path, [journal.row_of(plays(301)[-1])])
    assert journal.read(path) == plays(301)
    assert parsed["_play"] == 301


def test_a_journal_that_was_changed_by_hand_is_read_as_it_is(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "plays.jsonl"
    journal.append(path, map(journal.row_of, plays(3)))
    journal.read(path)
    first, *rest = path.read_text(encoding="utf-8").strip().split("\n")
    path.write_text("\n".join([*rest, first, first, "{damaged"]), encoding="utf-8")
    a, b, c = plays(3)
    for _ in range(2):
        caplog.clear()
        assert journal.read(path) == [b, c, a, a]
        assert "unreadable line" in caplog.text
    path.unlink()
    assert journal.read(path) == []


def test_a_playlist_that_is_saved_as_it_was_keeps_its_date(cfg: MusicConfig) -> None:
    store = fill(cfg, "Mix")
    path = store.index_path("Mix")
    long_ago = NOON.timestamp()
    os.utime(path, (long_ago, long_ago))
    told: list[str] = []
    store.exporters = (lambda name, entries, dry_run: told.append(name),)
    snapshots = len(Snapshots(cfg.state_dir).list("Mix"))
    store.save("Mix", store.load("Mix"))
    assert path.stat().st_mtime == long_ago
    assert (len(Snapshots(cfg.state_dir).list("Mix")), told) == (snapshots, ["Mix"])
    store.save("New", [])
    assert store.exists("New")


def test_the_songs_are_looked_at_less_often_than_the_playlists(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [100.0]
    looked: Counter[Path] = Counter()
    real = events.stamp
    monkeypatch.setattr(events, "stamp", lambda *dirs: looked.update(dirs) or real(*dirs))
    monkeypatch.setattr(events, "time", type("Clock", (), {"monotonic": staticmethod(lambda: clock[0])}))

    class Stop(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            clock[0] += timeout or 0
            if clock[0] == 103:
                (cfg.tracks_dir / "New - Song.mp3").write_bytes(b"")
            return clock[0] > 110

    told = list(events.library_changes(lambda: cfg, Stop()))
    assert told == [{"type": "library", "playlists": None}]
    assert looked == {cfg.playlists_dir: 11, cfg.tracks_dir: 3}


def test_a_new_cover_does_not_look_at_every_picture(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = [f"T{i}.mp3" for i in range(4)]
    for i, name in enumerate(names):
        embed(cfg.tracks_dir / name, (3, JPEG + bytes([i])))
    tidied = counted(monkeypatch, cover_module, "_tidy")
    parsed = counted(monkeypatch, cover_module, "read_text")
    covers(cfg, names[:1])
    for name in names[1:]:
        [found] = covers(cfg, [name])
        assert found is not None
    assert tidied["_tidy"] == 1
    parsed.clear()
    for _ in range(3):
        assert None not in covers(cfg, names)
    assert parsed["read_text"] <= 1
    rows = json.loads((cfg.state_dir / "covers/index.json").read_text(encoding="utf-8"))
    assert sorted(rows) == names

"""What the phone tells: likes, and songs that were heard."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, tzinfo
from typing import Any

import pytest

from musicctl.app import App, open_app
from musicctl.core.config import MusicConfig
from musicctl.core.lock import library_lock
from musicctl.errors import UsageError
from musicctl.history import HISTORY, Play, journal
from musicctl.history.mpris import MPRIS
from musicctl.history.phone import PHONE
from musicctl.phone import Api, refreshing, telling
from musicctl.phone.ids import song_id
from tests.phone.asking import XML, api_of, ask, ask_xml

ONE, TWO = song_id("Alpha - One.mp3"), song_id("Beta - Two.mp3")
THEN = 1_790_000_000_000
"""Milliseconds since 1970: a time in 2026."""


@pytest.fixture
def api(cfg: MusicConfig) -> Api:
    return api_of(cfg)


def told(api: Api, **params: Any) -> dict[str, Any]:
    return ask(api, "scrobble", **params)


def liked(api: Api) -> list[str]:
    return [song["title"] for song in ask(api, "getStarred2")["starred2"]["song"]]


def in_the_playlist(cfg: MusicConfig) -> list[str]:
    store = open_app(cfg).store
    return [entry.filename for entry in store.load("Liked")] if "Liked" in store.names() else []


def test_a_like_on_the_phone_is_one_on_the_computer(api: Api, cfg: MusicConfig) -> None:
    """The app sees it at once, not only when the library is read again."""
    assert liked(api) == []
    assert ask(api, "star", id=[ONE, TWO])["status"] == "ok"
    assert in_the_playlist(cfg) == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert sorted(liked(api)) == ["One", "Two"]
    assert "starred" in ask(api, "getSong", id=ONE)["song"]
    assert ask(api, "star", id=ONE)["status"] == "ok", "liked already"
    assert ask(api, "unstar", id=ONE)["status"] == "ok"
    assert in_the_playlist(cfg) == ["Beta - Two.mp3"]
    assert liked(api) == ["Two"]
    [song] = ask_xml(api, "getStarred2").iter(f"{XML}song")
    assert song.get("title") == "Two"


@pytest.mark.parametrize("endpoint", ["star", "unstar", "scrobble"])
@pytest.mark.parametrize(
    ("params", "code"), [({}, 10), ({"id": "s0"}, 70), ({"id": [ONE, "../secret.mp3"]}, 70)]
)
def test_only_songs_of_the_library_can_be_told(
    api: Api, cfg: MusicConfig, endpoint: str, params: dict[str, Any], code: int
) -> None:
    """One that is not known, and nothing of the whole request is done."""
    assert ask(api, endpoint, **params)["error"]["code"] == code
    assert in_the_playlist(cfg) == [] and PHONE.plays(cfg) == []


def test_a_like_makes_no_playlist_where_the_disk_is_gone(api: Api, cfg: MusicConfig) -> None:
    assert ask(api, "star", id=ONE)["status"] == "ok"
    cfg.playlists_dir.rename(cfg.playlists_dir.with_name("away"))
    assert ask(api, "star", id=TWO)["status"] == "failed"
    assert not cfg.playlists_dir.exists()


def test_twenty_likes_do_not_wait_for_twenty_refreshes(
    api: Api, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each player is asked once, after the answers, and has them all then."""
    refreshed: list[tuple[list[str], int]] = []

    def refresh(_app: App, playlists: list[str]) -> None:
        refreshed.append((playlists, len(in_the_playlist(cfg))))

    monkeypatch.setattr(App, "refresh", refresh)
    monkeypatch.setattr(refreshing, "DELAY_SECONDS", 0.5)
    everything = [song["id"] for song in ask(api, "search3", query="")["searchResult3"]["song"]]
    for ident in everything:
        assert ask(api, "star", id=ident)["status"] == "ok"
    assert refreshed == []
    deadline = time.monotonic() + 10
    while not refreshed and time.monotonic() < deadline:
        time.sleep(0.02)
    assert refreshed == [(["Liked"], len(everything))]


@pytest.fixture(autouse=True)
def no_refresh_after_the_test(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """One that still waits would meet the next test."""
    monkeypatch.setattr(refreshing, "DELAY_SECONDS", 0.0)
    yield
    for thread in threading.enumerate():
        if isinstance(thread, threading.Timer):
            thread.join()


@pytest.mark.parametrize("kind", ["albumId", "artistId"])
def test_albums_and_artists_cannot_be_liked(api: Api, cfg: MusicConfig, kind: str) -> None:
    """Said plainly: an app that hears "ok" would show a heart that nobody keeps."""
    assert ask(api, "star", **{kind: "a1", "id": ONE})["error"]["code"] == 50
    assert in_the_playlist(cfg) == []


def test_a_song_heard_on_the_phone_counts(api: Api, cfg: MusicConfig) -> None:
    assert told(api, id=ONE, time=THEN)["status"] == "ok"
    [play] = HISTORY.get("all").plays(cfg)
    assert (play.title, play.artist, play.player) == ("One", "Alpha", "phone")
    assert play.played_at == datetime.fromtimestamp(THEN / 1000, UTC)
    assert play.path == str(cfg.tracks_dir / "Alpha - One.mp3")
    assert ask(api_of(cfg), "getSong", id=ONE)["song"]["playCount"] == 1


def test_a_song_that_only_begins_is_no_play(api: Api, cfg: MusicConfig) -> None:
    assert told(api, id=ONE, submission="false")["status"] == "ok"
    assert PHONE.plays(cfg) == []


def test_a_play_that_is_told_twice_is_one(api: Api, cfg: MusicConfig) -> None:
    for at in (THEN, THEN, THEN + 900):
        told(api, id=ONE, time=at)
    told(api, id=TWO)
    told(api, id=TWO)
    assert [play.title for play in PHONE.plays(cfg)] == ["One", "Two"]


def test_a_song_on_repeat_is_several_plays(cfg: MusicConfig) -> None:
    """Three minutes long: told at half of it each time, or late."""
    at = [datetime.fromtimestamp(THEN / 1000 + seconds, UTC) for seconds in (0, 180, 360, 180, 420)]
    new = [PHONE.record(cfg, Play(when, "Alpha", "One", "/one.mp3", 180)) for when in at]
    assert new == [True, True, True, False, False]


def test_a_clock_that_was_set_back_loses_no_play(
    api: Api, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Other services get what was noted after the last one that they have."""
    told(api, id=ONE, time=THEN)
    [first] = PHONE.plays(cfg)

    class Earlier(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
            return datetime.fromtimestamp(THEN / 1000, tz)

    monkeypatch.setattr(journal, "datetime", Earlier)
    PHONE.record(cfg, Play(datetime.fromtimestamp(THEN / 1000, UTC), "Beta", "Two", "/two.mp3"))
    assert [play.title for play in PHONE.plays(cfg, since=first.cursor)] == ["Two"]


def test_plays_of_days_without_a_connection_come_together(api: Api, cfg: MusicConfig) -> None:
    """In any order; they are sorted by when they were heard, and all count as new for other services."""
    before = datetime.now(UTC)
    told(api, id=[TWO, ONE], time=[THEN + 86_400_000, THEN])
    assert [play.title for play in PHONE.plays(cfg)] == ["One", "Two"]
    assert len(PHONE.plays(cfg, since=before)) == 2


@pytest.mark.parametrize("at", ["", "soon", "-5", "0", "٣", "9" * 400, str(THEN * 2)])
def test_a_time_that_cannot_be_is_now(api: Api, cfg: MusicConfig, at: str) -> None:
    assert told(api, id=ONE, time=at)["status"] == "ok"
    [play] = PHONE.plays(cfg)
    assert abs(play.played_at.timestamp() - time.time()) < 60


def test_a_song_heard_here_and_told_by_the_phone_is_one_listen(api: Api, cfg: MusicConfig) -> None:
    """For example when the app plays on the speakers of this computer."""
    at = datetime.fromtimestamp(THEN / 1000 + 5, UTC)
    here = Play(at, "Alpha", "One", str(cfg.tracks_dir / "Alpha - One.mp3"), 180, heard=170)
    MPRIS.record(cfg, here)
    MPRIS.note(cfg, here)
    told(api, id=ONE, time=THEN)
    [play] = HISTORY.get("all").plays(cfg)
    assert play.heard == 170


def test_plays_of_the_phone_can_be_a_source_of_their_own(api: Api, cfg: MusicConfig) -> None:
    told(api, id=ONE, time=THEN)
    assert HISTORY.get("phone").configured(cfg)
    assert [play.title for play in HISTORY.get("phone").plays(cfg)] == ["One"]
    with pytest.raises(UsageError, match="--from phone"):
        HISTORY.get("all").to_scrobble(cfg)  # type: ignore[attr-defined]


def test_a_like_while_something_else_changes_the_library_gets_the_reason(
    api: Api, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(telling, "BUSY_SECONDS", 0.0)
    with library_lock(cfg.state_dir):
        answer = ask(api, "star", id=ONE)
    assert answer["status"] == "failed" and "being changed" in answer["error"]["message"]
    assert ask(api, "star", id=ONE)["status"] == "ok"

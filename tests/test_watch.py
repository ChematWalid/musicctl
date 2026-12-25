"""Live scrobbling: listening time, the play journal, and the whole command with a fake busctl."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from musicctl.core.config import MusicConfig, load_config
from musicctl.core.lock import library_lock
from musicctl.errors import MusicctlError
from musicctl.history import HISTORY, Play
from musicctl.history.mpris import MPRIS, journal_path
from musicctl.history.scrobble import load_cursors, scrobble
from musicctl.services import watch
from musicctl.services.listening import Playback, Tracker, to_playback
from musicctl.services.watch import watched_players
from tests.conftest import OTHER_PLAYERS, executable, on_linux, wait_for
from tests.fakes import FakeServer

SONG = Playback("mpv", "Alpha", "One", duration=200)


def feed(tracker: Tracker, *steps: tuple[float, Playback | None]) -> list[tuple[str, str]]:
    """Events of `(seconds, state)` snapshots of one player, without the ends of songs."""
    events = []
    for now, state in steps:
        events += tracker.update({1: state} if state else {}, now)
    return [(kind, play.title) for kind, play in events if kind != "end"]


def changed(state: Playback, **changes: Any) -> Playback:
    return Playback(**{**state.__dict__, **changes})


def test_play_counts_after_half_the_track_without_pauses() -> None:
    """99 seconds are heard, and 440 paused."""
    paused = changed(SONG, playing=False)
    tracker = Tracker()
    assert feed(tracker, (0, SONG), (60, paused)) == [("now", "One")]
    assert feed(tracker, (500, SONG), (539, SONG)) == []
    assert tracker.due() == 1
    assert feed(tracker, (540, SONG), (560, SONG)) == [("play", "One")]


def test_seeking_is_not_listening() -> None:
    assert feed(Tracker(), (0, SONG), (5, changed(SONG, position=190.0)), (15, None)) == [("now", "One")]


@pytest.mark.parametrize(
    ("duration", "heard", "counts"), [(900, 239, 0), (900, 240, 1), (0, 239, 0), (0, 240, 1), (29, 29, 0)]
)
def test_four_minutes_are_enough_and_short_tracks_never_count(duration: int, heard: int, counts: int) -> None:
    song = changed(SONG, duration=duration)
    assert feed(Tracker(), (0, song), (heard, None)).count(("play", "One")) == counts


def test_repeat_counts_again_but_seeking_back_does_not() -> None:
    tracker = Tracker()
    back = changed(SONG, position=1.0)
    assert feed(tracker, (0, SONG), (150, back), (199, SONG)) == [("now", "One"), ("play", "One")]
    assert feed(tracker, (299, SONG), (300, SONG)) == [("play", "One")]


def test_a_skipped_track_is_not_announced_and_late_metadata_keeps_the_time() -> None:
    other = changed(SONG, title="Two", duration=0)
    tracker = Tracker()
    assert feed(tracker, (0, SONG), (2, other), (52, changed(other, duration=100))) == [("now", "Two")]
    assert feed(tracker, (53, None)) == [("play", "Two")]


def test_restarted_watcher_does_not_count_the_same_listen_twice() -> None:
    """It is on repeat."""
    song = changed(SONG, duration=600, position=250.0)
    tracker = Tracker(recorded=lambda state: datetime.now(UTC))
    assert feed(tracker, (0, song), (340, song)) == [("now", "One")]
    assert feed(tracker, (590, song)) == [("play", "One")]


def props(**meta: Any) -> dict[str, Any]:
    data = {f"{'mpris' if k == 'length' else 'xesam'}:{k}": {"data": v} for k, v in meta.items()}
    return {
        "PlaybackStatus": {"data": "Playing"},
        "Metadata": {"data": data},
        "Position": {"data": 2_000_000},
    }


def test_playback_from_mpris_properties(cfg: MusicConfig) -> None:
    full = to_playback("vlc", props(artist=["A", "B"], title="T", length=9_900_000), cfg.tracks_dir)
    assert full == Playback("vlc", "A, B", "T", duration=9, position=2.0)
    url = (cfg.tracks_dir / "Alpha - One.mp3").as_uri()
    untagged = to_playback("mpv", props(title="Alpha - One.mp3", url=url), cfg.tracks_dir)
    assert untagged and (untagged.artist, untagged.title) == ("Alpha", "One")
    assert untagged.path == str(cfg.tracks_dir / "Alpha - One.mp3")
    assert to_playback("mpv", props(title="holiday.mkv", url="file:///v/holiday.mkv"), cfg.tracks_dir) is None
    assert to_playback("mpv", {"PlaybackStatus": {"data": "Stopped"}}, cfg.tracks_dir) is None


class Target:
    """Accepts plays; fails from the `fail_at`-th call on."""

    name = "listenbrainz"
    fail_at = 99

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        if len(self.calls) >= self.fail_at:
            raise MusicctlError("down")
        self.calls.append([p.title for p in plays])
        return len(plays)


@pytest.fixture
def target(monkeypatch: pytest.MonkeyPatch) -> Target:
    fake = Target()
    monkeypatch.setitem(HISTORY._items, "listenbrainz", fake)
    return fake


def test_play_that_started_first_but_ended_last_is_still_sent(cfg: MusicConfig, target: Target) -> None:
    """The cursor of cliamp is another one."""
    now = datetime.now(UTC)
    MPRIS.record(cfg, Play(now - timedelta(minutes=2), "A", "short", duration=60))
    scrobble(cfg, [], source="mpris")
    MPRIS.record(cfg, Play(now - timedelta(minutes=9), "A", "long", duration=600))
    scrobble(cfg, [], source="mpris")
    assert target.calls == [["short"], ["long"]]
    assert set(load_cursors(cfg)) == {"mpris:listenbrainz"}


def test_accepted_batches_are_not_sent_again_after_a_failure(cfg: MusicConfig, target: Target) -> None:
    start = datetime.now(UTC) - timedelta(days=1)
    for i in range(60):
        MPRIS.record(cfg, Play(start + timedelta(minutes=i), "A", str(i), duration=60))
    target.fail_at = 1
    [result] = scrobble(cfg, [], source="mpris")
    assert (result.submitted, bool(result.error)) == (50, True)
    target.fail_at = 99
    scrobble(cfg, [], source="mpris")
    assert [title for call in target.calls for title in call] == [str(i) for i in range(60)]


def test_journal_survives_a_cut_line_and_a_clock_set_back(cfg: MusicConfig) -> None:
    now = datetime.now(UTC)
    MPRIS.record(cfg, Play(now, "A", "one"))
    path = journal_path(cfg)
    path.write_text(path.read_text().replace(str(now.year), str(now.year + 1)) + '\n{"played_at": "20')
    MPRIS.record(cfg, Play(now, "A", "two"))
    plays = sorted(MPRIS.plays(cfg), key=lambda p: p.cursor)
    assert [p.title for p in plays] == ["one", "two"]


def test_scrobble_waits_for_another_one(cfg: MusicConfig, target: Target) -> None:
    with library_lock(cfg.state_dir, filename="scrobble.lock"):
        scrobble(cfg, [], source="mpris", dry_run=True)
        with (
            pytest.raises(MusicctlError, match=r"scrobble\.lock"),
            library_lock(cfg.state_dir, timeout=0, filename="scrobble.lock"),
        ):
            pass


def test_a_play_goes_on_when_the_players_cannot_be_read_once(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = [{1: SONG}, None, {1: SONG}, None, None]

    def heard(*_: object) -> dict[int, Playback]:
        if (answer := answers.pop(0)) is None:
            raise MusicctlError("no answer in time")
        return answer

    monkeypatch.setattr(watch, "read_players", heard)
    ears = watch.Ears(cfg, ["vlc"])
    assert [ears.now() for _ in range(5)] == [{1: SONG}, {1: SONG}, {1: SONG}, {1: SONG}, {}]


def test_players_setting(sandbox: Path, cfg: MusicConfig) -> None:
    assert watched_players(cfg) == ["mpv", "cliamp", "vlc", "audacious"]
    path = sandbox / "config.toml"
    path.write_text(path.read_text() + '\n[watch]\nplayers = "mpv"\n')
    with pytest.raises(ValueError, match="list"):
        watched_players(load_config(path))


BUSCTL = """#!/bin/sh
case "$*" in
  *monitor*) exec sleep 60 ;;
  *list*) cat {dir}/names.json ;;
  *" :1.1 "*) cat {dir}/mpv.json ;;
  *" :1.2 "*) cat {dir}/cliamp.json ;;
  *) exit 1 ;;
esac
"""


@on_linux(OTHER_PLAYERS)
def test_watch_records_mpv_and_submits_cliamp_from_its_own_history(
    sandbox: Path, fake: tuple[FakeServer, str]
) -> None:
    """
    One mpv has two names. The rule is scaled down, so that the test does not listen for 15 seconds. Of
    songs that start together, only the latest is told. It was noted when the watcher was stopped.
    """
    server, url = fake
    bindir = sandbox / "bin"
    bindir.mkdir()
    for player in ("mpv", "cliamp"):
        state = props(artist=[player], title="Song", length=30_000_000)
        (sandbox / f"{player}.json").write_text(json.dumps({"data": [state]}))
    owners = {"mpv": 1, "mpv.instance7": 1, "cliamp": 2, "firefox": 3}
    names = [
        {"name": f"org.mpris.MediaPlayer2.{n}", "pid": i, "connection": f":1.{i}"} for n, i in owners.items()
    ]
    (sandbox / "names.json").write_text(json.dumps(names))
    history = [{"played_at": "2026-11-28T10:00:00Z", "title": "cliamp - Song", "duration_secs": 30}]
    (sandbox / "history.json").write_text(json.dumps(history))
    for name, script in {
        "busctl": BUSCTL.format(dir=sandbox),
        "cliamp": f"#!/bin/sh\ncat {sandbox}/history.json\n",
    }.items():
        (bindir / name).write_text(script)
        executable(bindir / name)
    config = sandbox / "config.toml"
    config.write_text(config.read_text() + f'\n[listenbrainz]\nuser = "me"\napi_url = "{url}"\n')
    code = (
        "import sys; from musicctl.services import listening; from musicctl.cli import main; "
        "listening.MAX_NEEDED = 1.0; listening.ANNOUNCE_SECONDS = 0.2; sys.exit(main(sys.argv[1:]))"
    )
    env = {**os.environ, "PATH": f"{bindir}:/usr/bin:/bin", "MUSICCTL_LISTENBRAINZ_TOKEN": "t"}
    proc = subprocess.Popen(
        [sys.executable, "-c", code, "-c", str(config), "--json", "watch"],
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        wait_for(lambda: len(listens(server, "import")) == 2, alive=lambda: proc.poll() is None)
    finally:
        proc.send_signal(signal.SIGTERM)
    output, _ = proc.communicate(timeout=15)
    assert proc.returncode == 0 and json.loads(output)["data"] == {"plays": 2}
    assert sorted(listens(server, "import")) == ["cliamp", "mpv"]
    assert listens(server, "playing_now")
    cfg = load_config(config)
    [recorded] = MPRIS.plays(cfg)
    assert recorded.player == "mpv" and (recorded.heard or 0) >= 1
    assert load_cursors(cfg)["listenbrainz"] == datetime(2026, 11, 28, 10, tzinfo=UTC)


def listens(server: FakeServer, kind: str) -> list[str]:
    bodies = [r[3] for r in server.requests if r[3]["listen_type"] == kind]
    return [p["track_metadata"]["artist_name"] for body in bodies for p in body["payload"]]

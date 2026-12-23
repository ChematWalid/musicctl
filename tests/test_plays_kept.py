"""The history that stays: the copy of cliamp's plays, all plays together, the time heard, and imports."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.errors import MusicctlError, UnreadableError
from musicctl.history import HISTORY, Play, journal
from musicctl.history.cliamp import CLIAMP
from musicctl.history.everything import with_times
from musicctl.history.imported import import_files
from musicctl.history.mpris import MPRIS, journal_path
from musicctl.history.scrobble import scrobble
from musicctl.services import last_played
from musicctl.services.listening import Playback, Tracker, recorded_before
from musicctl.services.place import Place, Song, Source
from musicctl.services.watch import Sender
from tests.conftest import executable

START = datetime(2026, 3, 1, 12, tzinfo=UTC)
SECRET = "203.0.113.7"

type Rows = list[dict[str, Any]]


@pytest.fixture
def cliamp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[Rows], None]:
    """Sets what a fake `cliamp history` lists."""
    bindir, data = tmp_path / "bin", tmp_path / "cliamp.json"
    bindir.mkdir()
    (bindir / "cliamp").write_text(f"#!/bin/sh\ncat '{data}'\n")
    executable(bindir / "cliamp")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}/usr/bin:/bin")
    data.write_text("[]")
    return lambda rows: (data.write_text(json.dumps(rows)), None)[1]


def entry(number: int, seconds: float | None = None, length: int = 200) -> dict[str, Any]:
    at = START + timedelta(seconds=number * 300 if seconds is None else seconds)
    title = f"Juno Reed - Song {number}"
    return {"played_at": at.isoformat(), "path": f"/m/{title}.mp3", "title": title, "duration_secs": length}


def everything(cfg: MusicConfig) -> list[Play]:
    return HISTORY.get("all").plays(cfg)


def titles(plays: list[Play]) -> list[str]:
    return [p.title for p in plays]


# ---- cliamp ---------------------------------------------------------------------------


def test_201_plays_of_cliamp_are_all_there(cfg: MusicConfig, cliamp: Callable[[Rows], None]) -> None:
    cliamp([entry(i) for i in range(200)])
    CLIAMP.keep(cfg)
    cliamp([entry(i) for i in range(1, 201)])  # it has dropped the first one
    for _ in range(2):
        assert titles(everything(cfg)) == titles(CLIAMP.plays(cfg)) == [f"Song {i}" for i in range(201)]


def test_a_song_that_replaces_its_earlier_play_in_cliamp_counts_twice(
    cfg: MusicConfig, cliamp: Callable[[Rows], None]
) -> None:
    cliamp([entry(1)])
    CLIAMP.keep(cfg)
    cliamp([entry(1, seconds=5000)])
    assert len(everything(cfg)) == 2


def test_an_empty_list_or_a_wrong_clock_loses_nothing(
    cfg: MusicConfig, cliamp: Callable[[Rows], None]
) -> None:
    ahead = (datetime.now(UTC) - START).total_seconds() + 90 * 86400
    cliamp([entry(1), entry(2, seconds=ahead), {**entry(3), "played_at": "0001-01-01T00:00:00Z"}])
    CLIAMP.keep(cfg)
    cliamp([])
    CLIAMP.keep(cfg)
    cliamp([entry(4)])  # later than the first, but before the one from the future
    assert titles(everything(cfg)) == ["Song 1", "Song 4", "Song 2"]


def test_two_that_copy_at_once_copy_nothing_twice(cfg: MusicConfig, cliamp: Callable[[Rows], None]) -> None:
    cliamp([entry(i) for i in range(100)])
    together = threading.Barrier(6)

    def keep() -> None:
        together.wait()
        CLIAMP.keep(cfg)

    threads = [threading.Thread(target=keep) for _ in range(6)]  # each one opens the lock for itself
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(journal.read(cfg.state_dir / journal.CLIAMP)) == 100


def test_without_a_place_for_the_copy_the_plays_are_still_shown(
    cfg: MusicConfig, cliamp: Callable[[Rows], None], caplog: pytest.LogCaptureFixture
) -> None:
    cliamp([entry(1)])
    cfg.state_dir.write_text("not a folder")
    if sys.platform != "win32":  # which says "not found" there
        with pytest.raises(UnreadableError):
            journal.read(cfg.state_dir / journal.CLIAMP)
    cfg.state_dir.unlink()
    (cfg.state_dir / journal.LOCK_FILENAME).mkdir(parents=True)  # which cannot be opened as a file
    with caplog.at_level("WARNING", "musicctl"):
        assert titles(CLIAMP.plays(cfg)) == ["Song 1"]
    assert "could not be copied" in caplog.text


def test_the_artist_can_be_apart_from_the_title(cfg: MusicConfig, cliamp: Callable[[Rows], None]) -> None:
    tagged = {**entry(1), "title": "Harbour", "artist": "Mira Vale", "album": "Tides"}
    both = {**entry(2), "title": "Mira Vale - Lanterns", "artist": "Mira Vale"}
    cliamp([tagged, both])
    assert [(p.artist, p.title, p.album) for p in CLIAMP.plays(cfg)] == [
        ("Mira Vale", "Harbour", "Tides"),
        ("Mira Vale", "Lanterns", ""),
    ]


def test_the_watcher_copies_also_when_nothing_is_sent(
    cfg: MusicConfig, cliamp: Callable[[Rows], None]
) -> None:
    cliamp([entry(1)])
    sender = Sender(cfg, [], lambda: None)
    sender.jobs.put(None)
    sender.run()
    assert titles(journal.read(cfg.state_dir / journal.CLIAMP)) == ["Song 1"]


# ---- Nothing old is sent --------------------------------------------------------------


class Target:
    name = "listenbrainz"

    def __init__(self) -> None:
        self.sent: list[str] = []

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        self.sent += titles(plays)
        return len(plays)


def test_only_what_cliamp_still_lists_is_sent(
    cfg: MusicConfig, cliamp: Callable[[Rows], None], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = Target()
    monkeypatch.setitem(HISTORY._items, "listenbrainz", target)
    import_files(cfg, [spotify(tmp_path, [listen("Imported")])])
    cliamp([entry(1)])
    CLIAMP.keep(cfg)
    cliamp([entry(2)])
    scrobble(cfg, [])  # a service that gets everything, as it has no cursor yet
    assert target.sent == ["Song 2"]
    assert titles(CLIAMP.plays(cfg)) == ["Song 1", "Song 2"]
    for source in ("all", "imported"):
        with pytest.raises(MusicctlError, match="sent"):
            scrobble(cfg, [], source=source)
    assert target.sent == ["Song 2"]


# ---- All plays together, and the time heard -------------------------------------------


def test_a_skip_is_no_play_and_unknown_times_are_estimated(
    cfg: MusicConfig, cliamp: Callable[[Rows], None]
) -> None:
    cliamp([entry(1, 0), entry(2, 29), entry(3, 59), entry(4, 159), entry(5, 9000), entry(6, 9999, length=0)])
    plays = everything(cfg)
    assert [(p.title, p.heard, p.estimated) for p in plays] == [
        ("Song 2", 30, True),
        ("Song 3", 100, True),  # until the next one
        ("Song 4", 200, True),  # at most its length
        ("Song 5", 200, True),
        ("Song 6", None, False),
    ]
    assert len(CLIAMP.plays(cfg)) == 6  # nothing is deleted


def test_a_song_that_has_just_begun_is_no_play_yet() -> None:
    play = Play(START, "Juno Reed", "Harbour", duration=200, player="cliamp")
    assert with_times([play], START + timedelta(seconds=5)) == []
    [begun] = with_times([play], START + timedelta(seconds=50))
    assert (begun.heard, begun.estimated) == (50, True)


def test_what_two_know_is_one_play_and_a_repeat_is_not(
    cfg: MusicConfig, cliamp: Callable[[Rows], None], tmp_path: Path
) -> None:
    local = [{**entry(1, 100 * i, length=100), "title": "Juno Reed, Mira Vale - Tides"} for i in range(3)]
    other = {**entry(2, 300), "title": "Ada Finch - Tides"}
    cliamp([*local, other])
    rows = [
        listen("Tides", begin=100 * i + 4, seconds=95) for i in range(3)
    ]  # Spotify names the first artist only
    import_files(cfg, [spotify(tmp_path, [*rows, listen("Tides", begin=9000)])])
    plays = everything(cfg)
    assert [(p.player, p.heard, p.estimated) for p in plays] == [
        *[("cliamp", 95, False)] * 3,
        ("cliamp", 200, True),
        ("spotify", 180, False),
    ]
    assert plays[0].path and plays[0].album == "Lanterns"


# ---- What the watcher records ---------------------------------------------------------

SONG = Playback("mpv", "Juno Reed", "Harbour", "/m/Juno Reed - Harbour.mp3", duration=200)


def test_the_end_of_a_song_tells_how_long_it_was_heard() -> None:
    tracker, events = Tracker(), []
    paused = Playback(**{**SONG.__dict__, "playing": False})
    for now, states in ((0, {1: SONG}), (120, {1: paused}), (500, {1: SONG}), (530, {})):
        events += tracker.update(states, now)
    assert [(kind, play.heard) for kind, play in events] == [("now", None), ("play", None), ("end", 150)]
    assert events[1][1].played_at == events[2][1].played_at
    tracker.update({1: SONG}, 1000)
    repeated = [*tracker.update({1: SONG}, 1250), *tracker.update({}, 1260)]
    assert [(kind, play.heard) for kind, play in repeated] == [("now", None), ("play", None), ("end", 200)]


def test_time_and_source_are_kept_beside_lines_that_an_older_version_reads(cfg: MusicConfig) -> None:
    play = Play(START, "Juno Reed", "Harbour", SONG.path, 200, "mpv", source="playlist:Gym")
    MPRIS.record(cfg, play)
    assert [(p.heard, p.source) for p in MPRIS.plays(cfg)] == [(None, "playlist:Gym")]  # it still plays
    for heard in (120, 180):  # the watcher was restarted in between
        MPRIS.note(cfg, Play(START, "Juno Reed", "Harbour", player="mpv", heard=heard))
    assert [(p.heard, p.source) for p in MPRIS.plays(cfg)] == [(180, "playlist:Gym")]
    known = {"played_at", "artist", "title", "path", "duration", "player", "logged_at"}
    assert (
        json.loads(journal_path(cfg).read_text()).keys() == known
    )  # any other makes an older musicctl drop the play


def test_a_line_of_an_older_or_newer_version_is_read(cfg: MusicConfig) -> None:
    old = {"played_at": START.isoformat(), "artist": "Mira Vale", "title": "Tides\u2028\x85", "path": ""}
    old |= {"duration": 100, "player": "vlc", "logged_at": START.isoformat()}
    journal.append(journal_path(cfg), [old, {**old, "mood": "calm"}])
    assert titles(MPRIS.plays(cfg)) == ["Tides\u2028\x85"] * 2


def test_a_restarted_watcher_goes_on_with_the_same_play(cfg: MusicConfig) -> None:
    began = datetime.now(UTC) - timedelta(seconds=140)
    MPRIS.record(cfg, Play(began, "Juno Reed", "Harbour", SONG.path, 200, "mpv"))
    tracker = Tracker(recorded_before(cfg))
    tracker.update({1: Playback(**{**SONG.__dict__, "position": 150.0})}, 0)
    [_now, (kind, play)] = tracker.update({}, 40)
    assert (kind, play.heard, play.played_at) == ("end", 190, began)


def test_only_songs_of_the_last_list_have_its_source(cfg: MusicConfig) -> None:
    songs = (Song(1, "/m/a.mp3", "A"), Song(2, "/m/b.mp3", "B"))
    source = Source("playlist", "Gym")
    cfg.state_dir.mkdir()
    last_played.save(cfg.state_dir, Place(songs, added={2: "next"}, source=source))
    found = [last_played.source_of_song(cfg.state_dir, name) for name in ("a.mp3", "b.mp3", "c.mp3")]
    assert found == [source, None, None]


# ---- Import ---------------------------------------------------------------------------


def listen(title: str | None, begin: float = 0, seconds: float = 180, **more: Any) -> dict[str, Any]:
    """An entry as Spotify writes it."""
    return {
        "ts": f"{START + timedelta(seconds=begin + seconds):%Y-%m-%dT%H:%M:%SZ}",
        "ms_played": int(seconds * 1000),
        "ip_addr": SECRET,
        "conn_country": "XX",
        "platform": "secret phone",
        "master_metadata_track_name": title,
        "master_metadata_album_artist_name": title and "Juno Reed",
        "master_metadata_album_album_name": title and "Lanterns",
        "spotify_track_uri": title and "spotify:track:1",
        "episode_name": None,
        **more,
    }


def spotify(folder: Path, *files: Rows) -> Path:
    path = folder / "my_spotify_data.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Data/ReadMeFirst.pdf", "no JSON")
        archive.writestr("Data/Other.json", json.dumps({"ip_addr": SECRET}))
        for i, rows in enumerate(files):
            archive.writestr(f"Data/Streaming_History_Audio_{i}.json", json.dumps(rows))
    return path


def test_an_import_keeps_songs_once_and_nothing_private(
    sandbox: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    rows = [
        listen("Harbour"),
        listen("Tides", begin=200, seconds=29.9),
        listen(None, begin=300, episode_name="A podcast"),
        listen("Tides", begin=600, seconds=30),
        listen("Tides", begin=900, ts="no time"),
    ]
    path = spotify(sandbox, rows, rows[:1])  # their files overlap
    config = ["-c", str(sandbox / "config.toml"), "--json"]

    def run(*args: str) -> dict[str, Any]:
        assert main([*config, *args, str(path)]) == 0
        data: dict[str, Any] = json.loads(capsys.readouterr().out)["data"]
        return data

    assert run("-n", "history", "import")["added"] == 2
    assert not (cfg.state_dir / journal.IMPORTED).exists()
    first = run("history", "import")
    assert (first["plays"], first["added"], datetime.fromisoformat(first["first"])) == (2, 2, START)
    assert run("history", "import")["added"] == 0
    [play, _] = HISTORY.get("imported").plays(cfg)
    assert (play.label, play.album, play.heard) == ("Juno Reed - Harbour", "Lanterns", 180)
    kept = "".join(f.read_text(errors="replace") for f in cfg.state_dir.rglob("*") if f.is_file())
    assert not any(private in kept + caplog.text for private in (SECRET, "secret phone", "conn_country"))


def test_a_file_that_is_something_else_imports_nothing(cfg: MusicConfig, tmp_path: Path) -> None:
    good = spotify(tmp_path, [listen("Harbour")])
    for text in ("[]", "{", '{"a": 1}', "[1]", '[{"endTime": "2025-01-01 10:00", "msPlayed": 99999}]'):
        bad = tmp_path / "bad.json"
        bad.write_text(text)
        with pytest.raises(MusicctlError, match=r"bad\.json"):
            import_files(cfg, [good, bad])
    with pytest.raises(MusicctlError, match="gone"):
        import_files(cfg, [tmp_path / "gone.zip"])
    assert HISTORY.get("imported").plays(cfg) == []


def test_a_single_json_file_can_be_imported(cfg: MusicConfig, tmp_path: Path) -> None:
    path = tmp_path / "Streaming_History_Audio_2025.json"
    path.write_text(json.dumps([listen("Harbour")]))
    assert import_files(cfg, [path]).added == 1


def test_an_import_without_a_file_is_a_mistake(sandbox: Path) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "history", "import"]) == 2


# ---- Speed ----------------------------------------------------------------------------


def test_50000_plays_take_less_than_a_second(cfg: MusicConfig) -> None:
    for name, player, shift in ((journal.CLIAMP, "cliamp", 0), (journal.IMPORTED, "spotify", 3)):
        plays = [
            Play(
                START + timedelta(seconds=200 * i + shift),
                f"Artist {i % 300}",
                f"Song {i % 2000}",
                duration=180,
                player=player,
            )
            for i in range(25_000)
        ]
        journal.append(cfg.state_dir / name, map(journal.row_of, plays))
    took = []
    for _ in range(4):  # the first one also reads the files; a busy computer slows some of them down
        began = time.process_time()
        assert len(everything(cfg)) == 25_000
        took.append(time.process_time() - began)
    assert min(took) < 1

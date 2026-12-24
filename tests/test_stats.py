"""`stats` sections: forgotten favourites, breakdowns, streaks in local time, coverage."""

from __future__ import annotations

import io
import json
import os
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from mutagen.id3 import APIC, ID3, TCON, TDRC

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.services.stats import gather_library_stats
from musicctl.smart.context import EvalContext
from tests.conftest import executable, read_time_zone

NOW = datetime(2026, 12, 15, 12, tzinfo=UTC)
BASE_KEYS = {
    "tracks_dir",
    "unique_tracks",
    "total_mib",
    "playlists",
    "history_source",
    "total_plays",
    "top_tracks",
    "top_artists",
}


@pytest.fixture
def local_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A zone ten hours behind UTC: evening plays have the next day's UTC date."""
    with monkeypatch.context() as zone:
        zone.setenv("TZ", "XXX+10")
        read_time_zone()
        yield
    read_time_zone()


def track(path: Path, header: bytes, size: int, *frames: object) -> None:
    """A playable constant-bitrate MP3 with tags."""
    path.write_bytes((header + bytes(size - 4)) * 100)
    tags = ID3()
    for frame in frames:
        tags.add(frame)
    tags.save(path)


@pytest.fixture
def lib(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> MusicConfig:
    """Four tracks: a tagged 320k one, a tagged 128k one with synced lyrics, two without any tags."""
    tracks = sandbox / "Tracks"
    cover = APIC(encoding=3, mime="image/png", type=3, desc="", data=b"x")
    pop = TCON(encoding=3, text=["Pop"])
    track(tracks / "Alpha - One.mp3", b"\xff\xfb\xe0\x64", 1044, pop, TDRC(encoding=3, text="1994"), cover)
    track(tracks / "Beta - Two.mp3", b"\xff\xfb\x90\x64", 417, pop, TDRC(encoding=3, text="2021-05-01"))
    (tracks / "Beta - Two.lrc").write_text("[00:01.00]hi")
    (sandbox / "bin").mkdir()
    monkeypatch.setenv("PATH", f"{sandbox / 'bin'}{os.pathsep}/usr/bin:/bin")
    plays(sandbox, {})
    return load_config(sandbox / "config.toml")


def plays(sandbox: Path, when: dict[str, list[datetime]]) -> None:
    """Make a `cliamp` executable report these plays."""
    rows = [{"played_at": t.isoformat(), "title": label} for label, times in when.items() for t in times]
    (sandbox / "plays.json").write_text(json.dumps(rows))
    script = sandbox / "bin" / "cliamp"
    script.write_text(f"#!/bin/sh\ncat '{sandbox / 'plays.json'}'\n")
    executable(script)


def section(cfg: MusicConfig, name: str, top: int = 10) -> object:
    ctx = EvalContext(cfg, open_app(cfg).store, now=NOW)
    return gather_library_stats(ctx, top, "cliamp", [name])[name]


def test_forgotten_needs_many_old_plays(lib: MusicConfig, sandbox: Path) -> None:
    """One is still played, one was never a favourite, and one is not in the library."""
    old, recent = NOW - timedelta(days=200), NOW - timedelta(days=20)
    history = {
        "Alpha - One": [old] * 4,
        "Beta - Two": [old] * 9 + [recent],
        "Gamma - Three": [old] * 2,
        "Delta - Four": [old] * 5,
        "Gone - Song": [old] * 9,
    }
    plays(sandbox, history)
    rows = section(lib, "forgotten")
    assert isinstance(rows, list)
    assert [(r["file"], r["plays"]) for r in rows] == [("Delta - Four.mp3", 5), ("Alpha - One.mp3", 4)]
    assert section(lib, "forgotten", top=1) == rows[:1]


def test_genres_decades_and_trends(lib: MusicConfig, sandbox: Path) -> None:
    december = NOW - timedelta(days=1)
    plays(sandbox, {"Alpha - One": [december, december], "Delta - Four": [NOW - timedelta(days=60)]})
    assert section(lib, "genres") == [
        {"genre": "Pop", "tracks": 2, "plays": 2},
        {"genre": "", "tracks": 2, "plays": 1},
    ]
    assert section(lib, "decades") == [
        {"decade": "1990s", "tracks": 1, "plays": 2},
        {"decade": "2020s", "tracks": 1, "plays": 0},
        {"decade": "", "tracks": 2, "plays": 1},
    ]
    months = section(lib, "trends")
    assert isinstance(months, list) and len(months) == 12
    assert months[0]["month"] == "2026-01" and months[0]["plays"] == 0
    assert months[-3] == {"month": "2026-10", "plays": 1, "top_artist": "Delta", "top_genre": ""}
    assert months[-1] == {"month": "2026-12", "plays": 2, "top_artist": "Alpha", "top_genre": "Pop"}
    assert months[-2] == {"month": "2026-11", "plays": 0, "top_artist": "", "top_genre": ""}


def test_days_and_months_are_local(lib: MusicConfig, sandbox: Path, local_time: None) -> None:
    """
    The evenings are 20:00 on 12, 13 and 14 December here, and 06:00 on the 13th, 14th and 15th in UTC; 1
    December 05:00 UTC is still November here. `NOW` is 02:00 on the 15th, so the play of yesterday keeps
    the run alive.
    """
    evenings = [datetime(2026, 12, d, 6, tzinfo=UTC) for d in (13, 14, 15)]
    plays(sandbox, {"Alpha - One": [*evenings, datetime(2026, 12, 1, 5, tzinfo=UTC)]})
    assert section(lib, "streaks") == {
        "active_days": 4,
        "current": 3,
        "longest": 3,
        "longest_from": "2026-12-12",
        "longest_to": "2026-12-14",
    }
    months = section(lib, "trends")
    assert isinstance(months, list) and [m["plays"] for m in months[-2:]] == [1, 3]


def test_broken_streak_and_no_history(lib: MusicConfig, sandbox: Path) -> None:
    days = [NOW - timedelta(days=d) for d in (2, 3, 8, 9, 10)]
    streaks = section(lib, "streaks")
    assert isinstance(streaks, dict) and streaks["longest"] == 0 and streaks["longest_from"] is None
    plays(sandbox, {"Alpha - One": days})
    streaks = section(lib, "streaks")
    assert isinstance(streaks, dict) and (streaks["current"], streaks["longest"]) == (0, 3)


def test_coverage(lib: MusicConfig) -> None:
    c = section(lib, "coverage")
    assert isinstance(c, dict)
    assert c["tracks"] == 4
    assert c["synced_lyrics"] == {"tracks": 1, "percent": 25.0}
    assert c["genre"]["tracks"] == 2 and c["year"]["tracks"] == 2 and c["cover"]["tracks"] == 1
    assert c["formats"] == [{"format": "mp3", "average_kbps": 112, "tracks": 4, "percent": 100.0}]
    assert [(b["kbps"], b["tracks"]) for b in c["bitrates"]] == [
        ("320k and more", 1),
        ("128k and more", 1),
        ("unknown", 2),
    ]


def test_command_keeps_the_overview_and_adds_sections(
    lib: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    config = ["-c", str(sandbox / "config.toml")]
    plays(sandbox, {"Alpha - One": [datetime(2020, 1, 1, hour, tzinfo=UTC) for hour in (11, 12, 13)]})
    assert main([*config, "stats"]) == 0
    overview = capsys.readouterr().out
    assert overview.startswith("Songs folder:") and overview.endswith("Top songs:\n    3x  Alpha - One\n")
    assert main([*config, "stats", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"].keys() == BASE_KEYS
    assert main([*config, "stats", "all"]) == 0
    text = capsys.readouterr().out
    assert text.startswith(overview.rstrip()) and "3x  Alpha - One  (last 20" in text
    assert "Synced lyrics" in text and "Longest: 1 day" in text
    assert main([*config, "stats", "typo"]) == 2
    capsys.readouterr()
    assert main([*config, "stats", "forgotten", "--json"]) == 0
    monkeypatch.setattr("sys.stdin", io.StringIO(capsys.readouterr().out))
    assert main([*config, "add", "-p", "Again", "--no-refresh"]) == 0
    assert "Alpha - One.mp3" in (sandbox / "Playlists" / "Again.m3u8").read_text()


def test_filters_find_what_coverage_counts(
    lib: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = ["-c", str(sandbox / "config.toml")]
    assert main([*config, "list", "--where", "synced:yes"]) == 0
    assert capsys.readouterr().out.strip() == "1. Beta - Two"
    assert main([*config, "list", "--where", "bitrate>200"]) == 0
    assert capsys.readouterr().out.strip() == "1. Alpha - One"


def test_an_index_from_an_older_version_is_rebuilt(lib: MusicConfig) -> None:
    """It is as if the older version had written the rows since."""
    lib.state_dir.mkdir()
    with sqlite3.connect(lib.state_dir / "search.db") as db:
        db.execute("CREATE TABLE files(id INTEGER PRIMARY KEY, name TEXT UNIQUE, stamp TEXT, lyrics TEXT)")
        db.execute("CREATE VIRTUAL TABLE fts USING fts5(title, artist, album, genre, lyrics)")
        db.execute("INSERT INTO files(name, stamp, lyrics) VALUES ('Old.mp3', '', '')")
    c = section(lib, "coverage")
    assert isinstance(c, dict) and c["synced_lyrics"]["tracks"] == 1
    with sqlite3.connect(lib.state_dir / "search.db") as db:
        db.execute("UPDATE files SET synced = NULL")
    assert section(lib, "coverage") == c

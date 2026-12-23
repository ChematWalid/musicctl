"""What `list` tells about whole playlists: each field, each order, and the same order as the window."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.core.manifest import pin_track, save_manifest
from musicctl.core.models import PlaylistEntry
from musicctl.core.playlist_info import (
    KINDS,
    PLAYLIST_SORTERS,
    PlaylistInfo,
    sort_playlists,
)
from musicctl.core.snapshots import Snapshots
from musicctl.query.text import parse_tracks
from musicctl.sync.state import SyncedPlaylists
from musicctl.ui.plural import long_time
from tests.test_playlist_command import A, B, call, write
from tests.test_query import lib as lib  # fixture
from tests.test_regressions import cli, extend
from tests.test_smart import library as library  # fixture

SHARED = Path(__file__).parent / "golden" / "playlists.json"


def info(name: str, **values: Any) -> PlaylistInfo:
    known: dict[str, Any] = {
        "tracks": 0, "pinned": 0, "favourite": False, "duration": 0, "untimed": 0, "artists": 0, "missing": 0, "updated": 1.0,
        "created": 1.0, "kind": "own", "source": None, "rule": None, "day": None, "front": [], "plays": None, "last_played": None,
        "sort_name": name.lower(),
    }  # fmt: skip
    return PlaylistInfo(name=name, **known | values)


def playlists() -> list[PlaylistInfo]:
    """Ties, what is not known, two scripts."""
    return [
        info("Empty", updated=5.5),
        info("Focus", tracks=20, duration=3900, artists=3, plays=0, updated=9, created=2),
        info("Gym", tracks=20, duration=3900, artists=9, plays=142, last_played=1700000000.5, created=3),
        info(
            "The Best", sort_name="best", tracks=3, duration=500, plays=7, last_played=1600000000, updated=9
        ),
        info("ليل", tracks=100, untimed=100, artists=9, plays=142, last_played=1700000000.6),
    ]


def test_the_window_sorts_playlists_like_musicctl() -> None:
    """The file is read by the tests of the window too. `UPDATE_GOLDEN=1` writes it."""
    orders = {}
    for key in PLAYLIST_SORTERS:
        for reverse in (False, True):
            found = playlists()
            sort_playlists(found, key, reverse)
            orders[f"{key} --reverse" if reverse else key] = [p.name for p in found]
    shared = {"playlists": [asdict(p) for p in playlists()], "orders": orders}
    if os.environ.get("UPDATE_GOLDEN"):
        SHARED.write_text(json.dumps(shared, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    assert json.loads(SHARED.read_text(encoding="utf-8")) == shared


@pytest.mark.parametrize(
    ("key", "expected", "reverse"),
    [
        ("name", "best empty focus gym ليل", "ليل gym focus empty best"),
        ("tracks", "ليل focus gym best empty", "empty best focus gym ليل"),
        # What is not known is last in both directions.
        ("duration", "best focus gym empty ليل", "focus gym best empty ليل"),
        ("plays", "gym ليل best focus empty", "focus best gym ليل empty"),
        ("last_played", "ليل gym best empty focus", "best gym ليل empty focus"),
        ("updated", "focus best empty gym ليل", "gym ليل empty focus best"),
        ("created", "gym focus empty best ليل", "empty best ليل focus gym"),
        ("artists", "gym ليل focus empty best", "empty best focus gym ليل"),
    ],
)
def test_each_key_in_both_directions(key: str, expected: str, reverse: str) -> None:
    for backwards, order in ((False, expected), (True, reverse)):
        found = playlists()
        sort_playlists(found, key, backwards)
        assert " ".join(p.sort_name for p in found) == order, f"{key} {backwards}"


def test_a_playlist_is_counted(lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    entries = [("Alpha - One", 60), ("Alpha, Béta - Four", 0), ("Beta - Two", 30), ("Alpha - One", 60)]
    files = {"Alpha, Béta - Four": "gone.mp3"}
    store = open_app(lib).store
    store.save(
        "Mix",
        [PlaylistEntry(n, label, f"../Tracks/{files.get(label, label + '.mp3')}") for label, n in entries],
    )
    pin_track(lib.state_dir, "Mix", A, "Alpha - One", 60)
    [mix] = [p for p in call(lib, capsys, "list")["data"] if p["name"] == "Mix"]
    assert {key: mix[key] for key in ("tracks", "pinned", "duration", "untimed", "artists", "missing")} == {
        "tracks": 4, "pinned": 1, "duration": 150, "untimed": 1, "artists": 2, "missing": 1,
    }  # fmt: skip
    assert mix["front"] == [A, B]
    assert mix["updated"] == pytest.approx(store.index_path("Mix").stat().st_mtime, abs=0.01)
    assert (mix["kind"], mix["source"], mix["plays"], mix["last_played"]) == ("own", None, None, None)


def test_only_with_plays_reads_the_history(
    lib: MusicConfig, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    write(lib, "Unheard", "Gamma - Three.mp3")
    write(lib, "Twice", A, A)
    rows = {p["name"]: p for p in call(lib, capsys, "list", "--playlists", "--with", "plays")["data"]}
    assert rows["Twice"]["plays"] == 3, "a song that is there twice counts once"
    assert rows["Twice"]["last_played"] == rows["Liked"]["last_played"] > 0
    assert (rows["Unheard"]["plays"], rows["Unheard"]["last_played"]) == (0, None)
    names = [p["name"] for p in call(lib, capsys, "list", "--playlists", "--sort", "plays")["data"]]
    assert names == ["Liked", "Twice", "Unheard"]
    monkeypatch.setattr("tests.test_smart.FakeHistory.plays", lambda *_a, **_k: pytest.fail("read"))
    for args in (
        ["list"],
        ["list", "--playlists", "--sort", "updated"],
        ["list", "--playlists", "--kind", "own"],
    ):
        assert call(lib, capsys, *args)["data"][0]["plays"] is None


def test_the_kind_tells_who_fills_a_playlist(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = extend(sandbox, '\n[smart."Top 50"]\nlimit = 50\n')
    for name in ("Mine", "top 50", "Theirs"):
        write(cfg, name, A)
    SyncedPlaylists(cfg.state_dir).set("spotify", ["Theirs", "top 50"])
    found = {p["name"]: (p["kind"], p["source"]) for p in call(cfg, capsys, "list")["data"]}
    assert found == {"Mine": ("own", None), "top 50": ("smart", None), "Theirs": ("followed", "spotify")}
    for kind, names in (("own", ["Mine"]), ("smart", ["top 50"]), ("daily", []), ("followed", ["Theirs"])):
        rows = call(cfg, capsys, "list", "--playlists", "--kind", kind)["data"]
        assert [p["name"] for p in rows] == names
    assert [p["rule"] for p in call(cfg, capsys, "list")["data"]] == [None, None, "Top 50"]


def test_a_daily_playlist_has_its_day(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("Monday Recommendation", "Mine"):
        write(cfg, name, A)
    monday = datetime(2026, 12, 21, 12)
    path = open_app(cfg).store.index_path("Monday Recommendation")
    os.utime(path, (monday.timestamp(), monday.timestamp()))
    rows = call(cfg, capsys, "list")["data"]
    found = {p["name"]: (p["kind"], p["day"]) for p in rows}
    assert found == {"Mine": ("own", None), "Monday Recommendation": ("daily", "2026-12-21")}
    assert {kind for kind, _ in found.values()} <= set(KINDS)


def test_created_is_the_first_that_is_known(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    def created(name: str) -> float:
        [row] = [p for p in call(cfg, capsys, "list")["data"] if p["name"] == name]
        return float(row["created"])

    def at(day: int) -> float:
        return datetime(2026, 1, day, tzinfo=UTC).timestamp()

    def snapshot(day: int, text: str) -> None:
        folder = Snapshots(cfg.state_dir).root / "Mix"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"202601{day:02}T000000000000Z.m3u8").write_text(text)

    path = cfg.playlists_dir / "Mix.m3u8"
    path.write_text("#EXTM3U\n")
    os.utime(path, (at(20), at(20)))
    assert created("Mix") == at(20), "nothing else is known"
    save_manifest(cfg.state_dir, {"Mix": [{"file": A, "added_at": "2026-01-15T00:00:00+00:00"}, {"file": B}]})
    assert created("Mix") == at(15)
    snapshot(5, "#EXTM3U\n")
    snapshot(8, "#EXTM3U\n")
    assert created("Mix") == at(5)
    snapshot(7, "")
    assert created("Mix") == at(7), "before, another playlist had the name"


def test_playlists_in_words(lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    for name, lengths in (("Gym", (3600, 300)), ("Half", (3600, 0)), ("Zero", (0,))):
        songs = [PlaylistEntry(n, f"Gamma - {n}", "../Tracks/Gamma - Three.mp3") for n in lengths]
        open_app(lib).store.save(name, songs)
    capsys.readouterr()
    assert cli(lib, "list") == 0
    text = capsys.readouterr().out
    assert "Gym: 2 tracks, 1 h 5 min\nHalf: 2 tracks, about 1 h\n" in text
    assert text.rstrip().endswith("Zero: 1 tracks")
    assert parse_tracks(open_app(lib).store, text) == [], "playlists are not songs for `add`"
    assert cli(lib, "list", "--playlists", "--sort", "last_played") == 0
    first, *others = capsys.readouterr().out.splitlines()
    assert first.startswith("Liked: ") and "plays, last played 20" in first
    assert others[0].endswith("never played")
    assert [long_time(n) for n in (40, 60, 3600, 90_061)] == ["40 s", "1 min", "1 h", "25 h 1 min"]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--playlists", "Liked"], "takes no playlist"),
        (["--playlists", "--where", "plays:0"], "no filter for songs"),
        (["--playlists", "--genre", "rock"], "no filter for songs"),
        (["--playlists", "--sort", "album"], "cannot be sorted by album"),
        (["--sort", "updated"], "musicctl list --playlists --sort updated"),
        (["--kind", "smart"], "musicctl list --playlists --kind"),
    ],
)
def test_options_that_do_not_fit(
    lib: MusicConfig, args: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(lib, "list", *args) == 2
    assert message in capsys.readouterr().err


def test_songs_are_still_sorted_without_playlists(
    lib: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "file" in call(lib, capsys, "list", "--sort", "plays")["data"][0]

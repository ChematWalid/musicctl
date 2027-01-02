"""Smart playlists: rule parsing, every filter, sorting, the command and auto-rebuild."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from tarab.app import open_app
from tarab.cli import main
from tarab.core.config import MusicConfig, load_config
from tarab.core.models import TrackResult
from tarab.errors import UsageError
from tarab.history import HISTORY, Play
from tarab.ops.edit import add_track
from tarab.smart.context import EvalContext
from tarab.smart.engine import evaluate
from tarab.smart.rules import parse_rule

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


class FakeHistory:
    name = "fakehist"
    local = True

    def __init__(self, plays: list[Play]) -> None:
        self._plays = plays

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        return self._plays


@pytest.fixture
def library(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> MusicConfig:
    """Tags, file ages, a playlist and play history for the four sandbox tracks."""
    tags = {
        "Alpha - One": ("Rock", "2001"),
        "Beta - Two": ("Hip-Hop", "2019"),
        "Gamma - Three": ("Rock", "2024"),
        "Delta - Four": ("", ""),
    }
    for stem, (genre, year) in tags.items():
        path = cfg.tracks_dir / f"{stem}.mp3"
        path.write_bytes(b"")
        ID3().save(path)
        audio = EasyID3(path)
        artist, title = stem.split(" - ")
        audio.update(
            {
                "artist": artist,
                "title": title,
                **({"genre": genre} if genre else {}),
                **({"date": year} if year else {}),
            }
        )
        audio.save()
    old = (NOW - timedelta(days=60)).timestamp()
    os.utime(cfg.tracks_dir / "Alpha - One.mp3", (old, old))
    os.utime(cfg.tracks_dir / "Beta - Two.mp3", (old, old))
    store = open_app(cfg).store
    for stem in ("Alpha - One", "Beta - Two"):
        add_track(
            store, "Liked", TrackResult(cfg.tracks_dir / f"{stem}.mp3", stem, 100), pin=False, position="end"
        )
    plays = [Play.from_label("Alpha - One", NOW - timedelta(days=d)) for d in (1, 2, 40)]
    plays += [Play.from_label("Beta - Two", NOW - timedelta(days=3))]
    monkeypatch.setitem(HISTORY._items, "fakehist", FakeHistory(plays))
    return cfg


def names(cfg: MusicConfig, **table: object) -> list[str]:
    rule = parse_rule("T", {"history": "fakehist", **table})
    return [
        c.filename.removesuffix(".mp3")
        for c in evaluate(rule, EvalContext(cfg, open_app(cfg).store, now=NOW))
    ]


def test_unknown_keys_and_bad_sort_are_rejected() -> None:
    with pytest.raises(UsageError, match="unknown key"):
        parse_rule("X", {"artsit": "typo"})
    with pytest.raises(UsageError, match="sort must be"):
        parse_rule("X", {"sort": "loudness"})


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ({"artist": "alpha"}, ["Alpha - One"]),
        ({"artist": ["beta", "gamma"], "sort": "title"}, ["Gamma - Three", "Beta - Two"]),
        ({"title": "^(one|two)$", "sort": "artist"}, ["Alpha - One", "Beta - Two"]),
        ({"genre": "rock", "sort": "year"}, ["Alpha - One", "Gamma - Three"]),
        ({"year_min": 2010, "sort": "year"}, ["Beta - Two", "Gamma - Three"]),
        ({"in_playlist": "liked", "sort": "artist"}, ["Alpha - One", "Beta - Two"]),
        ({"not_in_playlist": ["Liked"], "sort": "artist"}, ["Delta - Four", "Gamma - Three"]),
        ({"played_min": 2}, ["Alpha - One"]),
        ({"played_min": 1, "played_within_days": 2}, ["Alpha - One"]),
        ({"never_played": True, "sort": "artist"}, ["Delta - Four", "Gamma - Three"]),
        ({"sort": "genre", "limit": 2}, ["Beta - Two", "Alpha - One"]),
        ({"sort": "plays", "limit": 2}, ["Alpha - One", "Beta - Two"]),
        ({"source": ["Liked"], "sort": "plays", "reverse": True}, ["Beta - Two", "Alpha - One"]),
    ],
)
def test_filters_and_sorting(library: MusicConfig, table: dict[str, object], expected: list[str]) -> None:
    assert names(library, **table) == expected


def test_added_within_days(library: MusicConfig) -> None:
    assert sorted(names(library, added_within_days=30)) == ["Delta - Four", "Gamma - Three"]


def test_smart_command_refreshes_and_tag_cache_is_reused(
    library: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = sandbox / "config.toml"
    path.write_text(
        path.read_text() + '\n[smart."Rock Picks"]\ngenre = "rock"\nsort = "year"\nreverse = true\n',
        encoding="utf-8",
    )
    cfg = ["-c", str(path)]
    assert main([*cfg, "smart", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"][0]["name"] == "Rock Picks"
    assert main([*cfg, "smart", "refresh", "--no-refresh", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"] == [{"name": "Rock Picks", "tracks": 2}]
    lines = (sandbox / "Playlists" / "Rock Picks.m3u8").read_text().splitlines()
    assert [Path(line).name for line in lines if line.endswith(".mp3")] == [
        "Gamma - Three.mp3",
        "Alpha - One.mp3",
    ]
    cache = json.loads((load_config(path).state_dir / "tags_cache.json").read_text())
    assert cache["Gamma - Three.mp3"]["year"] == 2024
    assert main([*cfg, "smart", "preview", "rock picks"]) == 0
    assert main([*cfg, "smart", "preview", "nope"]) == 2

"""YouTube Music source, push service and sink (helpers mocked: no network, no account)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.models import TrackResult
from musicctl.ops.edit import add_track
from musicctl.services import ytmusic as yt_service
from musicctl.sources import SOURCES
from musicctl.sources import ytmusic as yt_source
from musicctl.sources.base import FetchRequest
from musicctl.sync.engine import SyncEngine, SyncOptions


def configure(sandbox: Path, extra: str) -> MusicConfig:
    path = sandbox / "config.toml"
    path.write_text(path.read_text() + extra, encoding="utf-8")
    return load_config(path)


def test_source_fetch_maps_helper_output_and_skips_library_without_auth(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = configure(
        sandbox,
        f'\n[ytmusic]\nplaylists = ["library", "PL1"]\nauth_file = "{sandbox.as_posix()}/none.json"\n',
    )
    calls: list[tuple[Any, ...]] = []

    def fake_helper(script: Path, *args: str, what: str) -> Any:
        calls.append((script.name, *args))
        return [
            {
                "song_id": "ytm:v1",
                "url": "https://music.youtube.com/watch?v=v1",
                "name": "One",
                "artists": ["Alpha"],
                "duration": 5,
                "list_name": "Mix",
                "list_url": "u",
                "list_position": 1,
            }
        ]

    monkeypatch.setattr(yt_source, "run_json_helper", fake_helper)
    [track] = SOURCES.get("ytmusic").fetch(cfg, FetchRequest(), sandbox)
    assert calls == [("ytm_playlists.py", "", '["PL1"]')]
    login = sandbox / "login.json"
    login.write_text("{}", encoding="utf-8")
    named_nothing = f'\n[ytmusic]\nauth_file = "{login.as_posix()}"\n'
    (sandbox / "config.toml").write_text(named_nothing, encoding="utf-8")
    SOURCES.get("ytmusic").fetch(load_config(sandbox / "config.toml"), FetchRequest(), sandbox)
    assert calls[1] == ("ytm_playlists.py", str(login), '["library"]'), "the way on after a login"
    assert (track.source_id, track.expected_stem, track.playlist) == ("ytm:v1", "Alpha - One", "Mix")


def test_sync_from_ytmusic_reuses_library_files(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = configure(sandbox, '\n[ytmusic]\nplaylists = ["PL1"]\n')
    monkeypatch.setattr(
        yt_source,
        "run_json_helper",
        lambda *a, **k: [
            {
                "song_id": "ytm:v2",
                "url": "x",
                "name": "Two",
                "artists": ["Beta"],
                "duration": 3,
                "list_name": "YT Mix",
                "list_url": "u",
                "list_position": 1,
            }
        ],
    )
    app = open_app(cfg)
    report = SyncEngine(cfg, app.store, app.sinks, SOURCES.get("ytmusic")).run(FetchRequest(), SyncOptions())
    assert report.playlists == ["YT Mix"] and report.downloaded == 0
    assert json.loads((cfg.state_dir / "tracks_index.json").read_text()) == {"ytm:v2": "Beta - Two.mp3"}


def test_push_without_auth_explains_how_to_log_in(sandbox: Path) -> None:
    add_track(
        open_app(load_config(sandbox / "config.toml")).store,
        "Mix",
        TrackResult(sandbox / "Tracks" / "Alpha - One.mp3", "Alpha - One", 1),
        pin=False,
    )
    assert main(["-c", str(sandbox / "config.toml"), "push", "ytmusic", "Mix"]) == 1


def test_sink_is_opt_in(sandbox: Path) -> None:
    cfg = load_config(sandbox / "config.toml")
    assert "ytmusic" not in [s.name for s in open_app(cfg).sinks]


def test_a_login_from_the_clipboard(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg, seen = load_config(sandbox / "config.toml"), []
    monkeypatch.setattr(yt_service, "clipboard_text", lambda: "cookie: x")
    monkeypatch.setattr(yt_service, "finish_auth", lambda cfg, headers: seen.append(headers))
    yt_service.run_auth(cfg, from_clipboard=True)
    assert seen == ["cookie: x"]


def test_a_login_alone_does_not_sync_the_whole_library(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """It may be there for pushing only. Plain `sync`, as the timer runs it, leaves it out and says so."""
    login = sandbox / "login.json"
    cfg = configure(
        sandbox, f'\n[ytmusic]\nauth_file = "{login.as_posix()}"\n[spotify]\nqueries = ["saved"]\n'
    )
    asked: list[str] = []
    for name in ("spotify", "ytmusic"):
        monkeypatch.setattr(SOURCES.get(name), "fetch", lambda *_, name=name: asked.append(name) or [])
    words = ["-c", str(cfg.path), "sync", "--no-refresh"]
    main(words)
    assert "is left out" not in capsys.readouterr().err, "nobody is logged in"
    login.write_text("{}", encoding="utf-8")
    main(words)
    said = capsys.readouterr().err
    assert "YouTube Music is left out" in said and "musicctl config edit" in said
    assert asked == ["spotify", "spotify"]
    main([*words, "ytmusic"])
    assert asked[-1] == "ytmusic"

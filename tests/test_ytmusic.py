"""YouTube Music source, push service and sink (helpers mocked: no network, no account)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.models import PlaylistEntry, TrackResult
from musicctl.ops.edit import add_track
from musicctl.services import ytmusic as yt_service
from musicctl.sources import SOURCES
from musicctl.sources import ytmusic as yt_source
from musicctl.sources.base import FetchRequest
from musicctl.sync.engine import SyncEngine, SyncOptions
from musicctl.sync.index import save_index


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


def test_push_uses_known_video_ids_and_records_new_ones(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = configure(sandbox, f'\n[ytmusic]\nauth_file = "{sandbox.as_posix()}/auth.json"\n')
    (sandbox / "auth.json").write_text("{}")
    save_index(cfg.state_dir, {"ytm:vA": "Alpha - One.mp3"})
    payloads: list[dict[str, Any]] = []

    def fake_helper(script: Path, auth: str, payload: str, what: str, progress: Any = None) -> Any:
        payloads.append(json.loads(Path(payload).read_text()))
        return {"playlist_id": "PLnew", "video_ids": ["vA", "vB", None]}

    monkeypatch.setattr(yt_service, "run_json_helper", fake_helper)
    entries = [
        PlaylistEntry(1, "Alpha - One", "../Tracks/Alpha - One.mp3"),
        PlaylistEntry(1, "Beta - Two", "../Tracks/Beta - Two.mp3"),
        PlaylistEntry(1, "Nobody - Gone", "../Tracks/Nobody - Gone.mp3"),
    ]
    assert yt_service.push_playlist(cfg, "Mix", entries) == (2, 1)
    assert payloads[0]["playlist_id"] is None
    assert [t["video_id"] for t in payloads[0]["tracks"]] == ["vA", None, None]
    yt_service.push_playlist(cfg, "Mix", entries)
    assert payloads[1]["playlist_id"] == "PLnew"  # second push replaces the same playlist
    assert [t["video_id"] for t in payloads[1]["tracks"]] == ["vA", "vB", None]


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


def test_auth_from_clipboard_passes_headers_file_to_helper(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = configure(sandbox, f'\n[ytmusic]\nauth_file = "{sandbox.as_posix()}/auth.json"\n')
    seen: list[str] = []

    def fake_run(cmd: list[str], check: bool) -> Any:
        seen.append(Path(cmd[-1]).read_text())
        return type("P", (), {"returncode": 0})()

    monkeypatch.setattr(yt_service, "spotdl_python", lambda: "python")
    monkeypatch.setattr(yt_service, "clipboard_text", lambda: "cookie: x\nx-goog-authuser: 0\n")
    monkeypatch.setattr(yt_service.subprocess, "run", fake_run)
    assert yt_service.run_auth(cfg, from_clipboard=True) == 0
    assert seen == ["cookie: x\nx-goog-authuser: 0\n"]

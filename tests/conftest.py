"""Shared fixtures: an isolated sandbox library with a config pointing at it."""

from __future__ import annotations

import io
import threading
from collections.abc import Iterator
from http.server import HTTPServer
from pathlib import Path

import pytest

from musicctl.core import config as config_module
from musicctl.core.config import MusicConfig, load_config
from tests.fakes import FakeServer


@pytest.fixture(autouse=True)
def isolate_from_real_library(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Guarantee no test can touch the user's real library, state, or players.

    HOME points at an empty temp dir, the default config path is redirected there, and
    player binaries are hidden from PATH lookups.
    """
    fake_home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setattr(config_module, "DEFAULT_CONFIG_PATH", fake_home / "missing-config.toml")
    monkeypatch.setattr(config_module, "LEGACY_CONFIG_PATH", fake_home / "missing-legacy.toml")
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)  # running players, the session bus
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))


@pytest.fixture
def sandbox(tmp_path: Path) -> Path:
    """Create Tracks/, Playlists/, state/ and a config.toml under `tmp_path`."""
    tracks = tmp_path / "Tracks"
    tracks.mkdir()
    for name in ("Alpha - One", "Beta - Two", "Gamma - Three", "Delta - Four"):
        (tracks / f"{name}.mp3").write_bytes(b"ID3fake-" + name.encode())
    (tmp_path / "Playlists").mkdir()
    (tmp_path / "config.toml").write_text(
        f"""
[paths]
tracks_dir = "{tracks}"
playlists_dir = "{tmp_path / "Playlists"}"
state_dir = "{tmp_path / "state"}"

[sync]
link_mode = "hardlink"
mpd_playlists_dir = "{tmp_path / "mpd"}"
""",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def cfg(sandbox: Path) -> MusicConfig:
    """Loaded `MusicConfig` for the sandbox library."""
    return load_config(sandbox / "config.toml")


@pytest.fixture
def fake() -> Iterator[tuple[FakeServer, str]]:
    """An in-process HTTP server recording requests; yields `(state, base_url)`."""
    state = FakeServer()
    httpd = HTTPServer(("127.0.0.1", 0), state.handler())
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield state, f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()

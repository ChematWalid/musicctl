"""The real programs from winget, installed while `musicctl serve` runs. Only where a workflow asks for it."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from tests.conftest import GUARD, NAMES, REAL_PATH, SONG_SECONDS, silent, wait_for

ASKED = "MUSICCTL_TEST_WINGET"
REAL_ENVIRONMENT = dict(os.environ)
"""Of who runs the tests: winget and what it installs know the real folders only."""
PACKAGES = {"mpv": "shinchiro.mpv", "yt-dlp": "yt-dlp.yt-dlp", "ffmpeg": "Gyan.FFmpeg"}

if ASKED not in os.environ:
    pytest.skip("it installs programs for all of the computer", allow_module_level=True)


def envelope(state: Path, *args: str) -> Any:
    """What the running server answers to a command line."""
    info = json.loads(state.read_text(encoding="utf-8"))
    host, _, port = info["url"].removeprefix("http://").rstrip("/").partition(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=600)
    body = {"jsonrpc": "2.0", "id": 1, "method": "command", "params": {"args": args}}
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {info['token']}"}
    connection.request("POST", "/", json.dumps(body), headers)
    return json.loads(connection.getresponse().read())["result"]


def ask(state: Path, *args: str) -> Any:
    answer = envelope(state, *args)
    assert answer["ok"], answer
    return answer["data"]


def found(state: Path) -> dict[str, bool]:
    return {it["name"]: it["found"] for it in ask(state, "setup")["programs"]}


def test_what_winget_installs_is_found_without_a_restart(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At the end mpv plays, which winget puts on no PATH."""
    winget = shutil.which("winget", path=REAL_PATH)
    assert winget, "This computer has no winget."
    monkeypatch.setattr(GUARD, "on", False)
    config = str(sandbox / "config.toml")
    for name in NAMES:
        song = sandbox / "Tracks" / f"{name}.mp3"
        silent(song, SONG_SECONDS)
        assert main(["-c", config, "-q", "add", str(song), "-p", "Mix"]) == 0
    (sandbox / "mpv.conf").write_text("ao=null\n", encoding="utf-8")
    line = [sys.executable, "-m", "musicctl", "-c", config, "serve", "--port", "0", "--with-stdin"]
    environment = REAL_ENVIRONMENT | {"MPV_HOME": str(sandbox)}
    state = sandbox / "state" / "serve.json"
    with subprocess.Popen(line, stdin=subprocess.PIPE, env=environment) as server:
        try:
            wait_for(state.is_file, alive=lambda: server.poll() is None)
            assert not any(found(state)[name] for name in PACKAGES), "they are not there before"
            for name, package in PACKAGES.items():
                install = [winget, "install", "--id", package, "--exact", "--silent", "--source", "winget"]
                agree = ["--accept-package-agreements", "--accept-source-agreements"]
                subprocess.run([*install, *agree], check=True, env=REAL_ENVIRONMENT)
                assert found(state)[name], name
            ask(state, "play", "Mix", "--background")
            assert ask(state, "player", "status")["state"] == "playing"
            ask(state, "player", "stop")
            missing = envelope(state, "auth", "ytmusic", "--start")
            assert missing["error"]["action"] == "install_spotdl"
            assert ask(state, "setup", "--install", "spotdl") == [{"name": "spotdl", "problem": ""}]
            assert "music.youtube.com" in ask(state, "auth", "ytmusic", "--start")["instructions"]
        finally:
            server.kill()

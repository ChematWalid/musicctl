"""Subsonic and Jellyfin sinks against in-process fake servers (no real server is installed)."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from musicctl.app import open_app
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.models import TrackResult
from musicctl.ops.edit import add_track
from musicctl.sinks.base import SINKS


class FakeServer:
    """Records requests; `routes[(method, path)]` returns the JSON body to send."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, dict[str, list[str]], Any]] = []
        self.routes: dict[tuple[str, str], Any] = {}

    def handler(self) -> type[BaseHTTPRequestHandler]:
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self) -> None:
                url = urlparse(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                server.requests.append((self.command, url.path, parse_qs(url.query), body))
                payload = server.routes.get((self.command, url.path), {})
                if callable(payload):
                    payload = payload(parse_qs(url.query))
                data = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_DELETE = _serve

            def log_message(self, *args: object) -> None:
                pass

        return Handler


@pytest.fixture
def fake() -> Iterator[tuple[FakeServer, str]]:
    state = FakeServer()
    httpd = HTTPServer(("127.0.0.1", 0), state.handler())
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield state, f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def setup_playlist(sandbox: Path, extra: str) -> MusicConfig:
    path = sandbox / "config.toml"
    path.write_text(path.read_text() + extra, encoding="utf-8")
    cfg = load_config(path)
    store = open_app(cfg).store
    for stem in ("Alpha - One", "Beta - Two"):
        add_track(store, "Mix", TrackResult(cfg.tracks_dir / f"{stem}.mp3", stem, 1), pin=False)
    return cfg


def ok(**body: Any) -> dict[str, Any]:
    return {"subsonic-response": {"status": "ok", **body}}


def test_subsonic_creates_playlist_with_matched_songs(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_SUBSONIC_PASSWORD", "pw")
    cfg = setup_playlist(sandbox, f'\n[sinks.subsonic]\nurl = "{url}"\nuser = "me"\n')
    server.routes[("GET", "/rest/getPlaylists")] = ok(playlists={"playlist": []})
    server.routes[("GET", "/rest/search3")] = ok(
        searchResult3={
            "song": [
                {"id": "s1", "title": "One", "artist": "Alpha", "path": "x/Alpha - One.mp3"},
                {"id": "s2", "title": "Two", "artist": "Beta"},
            ]
        }
    )
    server.routes[("GET", "/rest/createPlaylist")] = ok()
    assert SINKS.get("subsonic").refresh(cfg, ["Mix"], dry_run=False) is True
    create = next(r for r in server.requests if r[1] == "/rest/createPlaylist")
    assert create[2]["name"] == ["Mix"] and create[2]["songId"] == ["s1", "s2"]
    assert create[2]["u"] == ["me"] and "p" not in create[2]  # token auth, never the password
    assert json.loads((cfg.state_dir / "subsonic_ids.json").read_text()) == {
        "Alpha - One.mp3": "s1",
        "Beta - Two.mp3": "s2",
    }


def test_subsonic_updates_existing_playlist_and_reports_missing(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_SUBSONIC_PASSWORD", "pw")
    cfg = setup_playlist(sandbox, f'\n[sinks.subsonic]\nurl = "{url}"\nuser = "me"\n')
    server.routes[("GET", "/rest/getPlaylists")] = ok(playlists={"playlist": [{"id": "p9", "name": "Mix"}]})
    server.routes[("GET", "/rest/search3")] = ok(
        searchResult3={"song": [{"id": "s1", "title": "One", "artist": "Alpha"}]}
    )
    server.routes[("GET", "/rest/createPlaylist")] = ok()
    assert (
        SINKS.get("subsonic").refresh(cfg, ["Mix"], dry_run=False) is False
    )  # Beta is missing on the server
    create = next(r for r in server.requests if r[1] == "/rest/createPlaylist")
    assert create[2]["playlistId"] == ["p9"] and create[2]["songId"] == ["s1"]


def test_subsonic_api_error_is_reported_not_raised(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_SUBSONIC_PASSWORD", "wrong")
    cfg = setup_playlist(sandbox, f'\n[sinks.subsonic]\nurl = "{url}"\nuser = "me"\n')
    server.routes[("GET", "/rest/getPlaylists")] = {
        "subsonic-response": {"status": "failed", "error": {"message": "Wrong username or password"}}
    }
    assert SINKS.get("subsonic").refresh(cfg, ["Mix"], dry_run=False) is False


def jellyfin_items(playlists: list[dict[str, str]]) -> Any:
    def route(query: dict[str, list[str]]) -> Any:
        if query.get("IncludeItemTypes") == ["Playlist"]:
            return {"Items": playlists}
        return {
            "Items": [
                {"Id": "i1", "Name": "One", "Artists": ["Alpha"], "Path": "/srv/Alpha - One.mp3"},
                {"Id": "i2", "Name": "Two", "Artists": ["Beta"]},
            ]
        }

    return route


def test_jellyfin_creates_missing_playlist(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_JELLYFIN_TOKEN", "tok")
    cfg = setup_playlist(sandbox, f'\n[sinks.jellyfin]\nurl = "{url}"\nuser_id = "u1"\n')
    server.routes[("GET", "/Items")] = jellyfin_items([])
    assert SINKS.get("jellyfin").refresh(cfg, ["Mix"], dry_run=False) is True
    [create] = [r for r in server.requests if r[0] == "POST" and r[1] == "/Playlists"]
    assert create[3] == {"Name": "Mix", "Ids": ["i1", "i2"], "UserId": "u1", "MediaType": "Audio"}


def test_jellyfin_replaces_items_of_existing_playlist(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_JELLYFIN_TOKEN", "tok")
    cfg = setup_playlist(sandbox, f'\n[sinks.jellyfin]\nurl = "{url}"\nuser_id = "u1"\n')
    server.routes[("GET", "/Items")] = jellyfin_items([{"Id": "p1", "Name": "Mix"}])
    server.routes[("GET", "/Playlists/p1/Items")] = {
        "Items": [{"PlaylistItemId": "e1"}, {"PlaylistItemId": "e2"}]
    }
    assert SINKS.get("jellyfin").refresh(cfg, ["Mix"], dry_run=False) is True
    [delete] = [r for r in server.requests if r[0] == "DELETE"]
    [add] = [r for r in server.requests if r[0] == "POST"]
    assert (delete[1], delete[2]["EntryIds"]) == ("/Playlists/p1/Items", ["e1,e2"])
    assert (add[1], add[2]["Ids"]) == ("/Playlists/p1/Items", ["i1,i2"])

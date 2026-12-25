"""Subsonic and Jellyfin sinks against in-process fake servers (no real server is installed)."""

from __future__ import annotations

import json
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.models import PlaylistEntry, TrackResult
from musicctl.errors import MusicctlError
from musicctl.ops.edit import add_track
from musicctl.sinks.base import SINKS
from musicctl.sinks.http import get_bytes, request_json
from musicctl.sinks.remote_match import Candidate, pick_match
from tests.fakes import FakeServer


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
    """The login has a token, never the password."""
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
    assert create[2]["u"] == ["me"] and "p" not in create[2]
    assert json.loads((cfg.state_dir / "subsonic_ids.json").read_text()) == {
        "Alpha - One.mp3": "s1",
        "Beta - Two.mp3": "s2",
    }


def test_subsonic_updates_existing_playlist_and_reports_missing(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Beta is missing on the server."""
    server, url = fake
    monkeypatch.setenv("MUSICCTL_SUBSONIC_PASSWORD", "pw")
    cfg = setup_playlist(sandbox, f'\n[sinks.subsonic]\nurl = "{url}"\nuser = "me"\n')
    server.routes[("GET", "/rest/getPlaylists")] = ok(playlists={"playlist": [{"id": "p9", "name": "Mix"}]})
    server.routes[("GET", "/rest/search3")] = ok(
        searchResult3={"song": [{"id": "s1", "title": "One", "artist": "Alpha"}]}
    )
    server.routes[("GET", "/rest/createPlaylist")] = ok()
    assert SINKS.get("subsonic").refresh(cfg, ["Mix"], dry_run=False) is False
    create = next(r for r in server.requests if r[1] == "/rest/createPlaylist")
    assert create[2]["playlistId"] == ["p9"] and create[2]["songId"] == ["s1"]


@pytest.mark.parametrize(
    "url", ["music.example/navidrome", "https://music.example/my music", "https://me:hunter2@music.example"]
)
def test_a_wrong_address_shows_no_login(url: str) -> None:
    for ask in (partial(request_json, "GET"), partial(get_bytes, headers={})):
        with pytest.raises(MusicctlError, match=r"music\.example") as failed:
            ask(f"{url}/rest/ping?u=me&t=hunter2&s=hunter2")
        assert "hunter2" not in str(failed.value)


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


def test_a_title_inside_another_is_another_song() -> None:
    entry = PlaylistEntry(1, "Juno Reed - Home Alone", "../Tracks/Juno Reed - Home Alone.mp3")
    wrong, right = Candidate("s1", "Home", "Juno Reed"), Candidate("s2", "Home Alone", "Juno Reed")
    assert pick_match(entry, [wrong]) is None
    assert pick_match(entry, [wrong, right]) == "s2"
    assert pick_match(entry, [Candidate("s3", "Home", "Juno Reed", f"x/{entry.filename}")]) == "s3"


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


def test_http_client_retries_unavailable_then_succeeds(
    fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from musicctl.sinks import http

    server, url = fake
    monkeypatch.setattr(http, "BACKOFF_SECONDS", 0.0)
    calls = {"n": 0}

    def flaky(query: dict[str, list[str]]) -> object:
        calls["n"] += 1
        return {"__status__": 503} if calls["n"] == 1 else {"ok": True}

    server.routes[("GET", "/x")] = flaky
    assert http.request_json("GET", url + "/x") == {"ok": True}
    assert calls["n"] == 2


@pytest.mark.parametrize(
    "command", ["refresh -p Radio", "refresh -p Mix Radio", "import Radio.m3u8 --no-download"]
)
def test_a_playlist_that_is_only_on_the_server_is_not_emptied(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    """The name may be a typing mistake. The import finds none of its songs, so it makes no playlist."""
    server, url = fake
    monkeypatch.setenv("MUSICCTL_SUBSONIC_PASSWORD", "pw")
    monkeypatch.chdir(sandbox)
    cfg = setup_playlist(sandbox, f'\n[sinks.subsonic]\nenabled = true\nurl = "{url}"\nuser = "me"\n')
    (sandbox / "Radio.m3u8").write_text("#EXTM3U\nnowhere.mp3\n")
    server.routes[("GET", "/rest/getPlaylists")] = ok(playlists={"playlist": [{"id": "p7", "name": "Radio"}]})
    server.requests.clear()
    assert main(["-c", str(cfg.path), *command.split()]) == (1 if "import" in command else 2)
    assert not [request for request in server.requests if request[1] == "/rest/createPlaylist"]

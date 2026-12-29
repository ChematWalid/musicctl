"""`musicctl auth status` and `--logout`."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from musicctl.core.config import MusicConfig
from musicctl.errors import MusicctlError
from musicctl.history import lastfm
from musicctl.server import Service
from musicctl.services import ytmusic
from musicctl.sources.spotify import auth as spotify
from tests.fakes import FakeServer

SECRET = "hunter2"


@pytest.fixture
def ready(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> Service:
    """A server for a library where every service can be logged in to."""
    monkeypatch.setenv("MUSICCTL_LASTFM_API_KEY", SECRET)
    monkeypatch.setenv("MUSICCTL_LASTFM_API_SECRET", SECRET)
    return Service(sandbox / "config.toml")


def save(path: Path, content: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content))
    return path


def rows(service: Service, *flags: str) -> list[dict[str, Any]]:
    answer = service.command(["auth", "status", *flags])
    assert answer["ok"] and SECRET not in json.dumps(answer)
    return list(answer["data"])


def states(service: Service, *flags: str) -> dict[str, Any]:
    return {row["service"]: (row["state"], row["account"], row["detail"]) for row in rows(service, *flags)}


def helps(service: Service) -> dict[str, str]:
    return {row["service"]: row["action"] for row in rows(service)}


def test_nothing_is_set_up(sandbox: Path) -> None:
    found = states(Service(sandbox / "config.toml"))
    assert found["spotify"] == found["ytmusic"] == ("disconnected", None, None)
    assert found["lastfm"][0] == "unconfigured"
    assert helps(Service(sandbox / "config.toml")) == {
        "spotify": "login_spotify",
        "ytmusic": "login_ytmusic",
        "lastfm": "set_secret",
    }
    assert "Not set: Last.fm API key and Last.fm API secret." in found["lastfm"][2]


def test_states_are_read_from_the_saved_logins(ready: Service, cfg: MusicConfig) -> None:
    assert states(ready) == dict.fromkeys(("spotify", "ytmusic", "lastfm"), ("disconnected", None, None))
    assert helps(ready) == {name: f"login_{name}" for name in ("spotify", "ytmusic", "lastfm")}
    save(spotify.token_file(), {"access_token": SECRET, "refresh_token": SECRET, "expires_at": 1})
    save(ytmusic.auth_file(cfg), {"cookie": SECRET})
    save(lastfm.session_path(cfg), {"key": SECRET, "name": "me"})
    assert states(ready) == {
        "spotify": ("connected", None, None),
        "ytmusic": ("connected", None, None),
        "lastfm": ("connected", "me", None),
    }
    assert set(helps(ready).values()) == {""}
    save(spotify.token_file(), {"access_token": SECRET})
    save(ytmusic.auth_file(cfg), f'{{"cookie": "{SECRET}')
    save(lastfm.session_path(cfg), {"pending_token": SECRET})
    assert states(ready) == {
        "spotify": ("expired", None, "The saved login cannot be renewed."),
        "ytmusic": ("expired", None, "The saved login cannot be read: it is damaged."),
        "lastfm": ("disconnected", None, "A login was started but not finished."),
    }


def test_check_asks_the_services(
    ready: Service, cfg: MusicConfig, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setattr(lastfm, "API", url + "/2.0/")
    server.routes[("GET", "/2.0/")] = {"user": {"name": "new name"}}
    save(spotify.token_file(), {"refresh_token": SECRET})
    save(ytmusic.auth_file(cfg), {"cookie": SECRET})
    save(lastfm.session_path(cfg), {"key": SECRET, "name": "me"})
    monkeypatch.setattr(spotify, "_helper", lambda cfg, reply, check: {"account": "ana"})
    monkeypatch.setattr(ytmusic, "run_json_helper", lambda *args, **options: {"refused": "Ended."})
    assert states(ready, "--check") == {
        "spotify": ("connected", "ana", None),
        "ytmusic": ("expired", None, "Ended."),
        "lastfm": ("connected", "new name", None),
    }
    server.routes[("GET", "/2.0/")] = lambda query: {
        "__status__": 403, "error": 9, "message": "Invalid session key",
    }  # fmt: skip
    assert states(ready, "--check")["lastfm"][0::2] == (
        "expired",
        "Your login at Last.fm has ended. Last.fm user.getInfo failed: Invalid session key",
    )

    def offline(*args: object, **options: object) -> None:
        raise MusicctlError("no network")

    monkeypatch.setattr(spotify, "_helper", lambda cfg, reply, check: {"unknown": "Try later."})
    assert states(ready, "--check")["spotify"] == ("connected", None, "Try later.")
    server.routes[("GET", "/2.0/")] = lambda query: {"__status__": 500}
    monkeypatch.setattr(ytmusic, "run_json_helper", offline)
    found = states(ready, "--check")
    assert found["ytmusic"] == ("connected", None, "no network")
    confirmed = {row["service"]: row["confirmed"] for row in rows(ready, "--check")}
    assert confirmed == {"spotify": False, "ytmusic": False, "lastfm": False}
    assert not any(row["confirmed"] for row in rows(ready)), "nobody was asked"
    assert found["lastfm"][:2] == ("connected", "me") and "HTTP 500" in found["lastfm"][2]


def test_logout_deletes_the_login(ready: Service, cfg: MusicConfig) -> None:
    """The second time there is nothing to delete."""
    files = {
        "spotify": spotify.token_file(),
        "ytmusic": ytmusic.auth_file(cfg),
        "lastfm": lastfm.session_path(cfg),
    }
    for name, path in files.items():
        save(path, {"key": SECRET, "refresh_token": SECRET})
        state = {"service": name, "state": "connected"}
        assert ready.command(["-n", "auth", name, "--logout"])["data"] == state and path.exists()
        for _ in range(2):
            answer = ready.command(["auth", name, "--logout"])
            assert answer["data"] == {"service": name, "state": "disconnected"} and not path.exists()


def test_spotify_token_is_where_spotdl_keeps_it() -> None:
    home = Path(os.environ["HOME"])
    (home / ".spotdl").mkdir()
    assert spotify.token_file() == home / ".spotdl/.spotipy"
    (home / ".config/spotdl").mkdir(parents=True)
    assert spotify.token_file() == home / ".config/spotdl/.spotipy"


@pytest.mark.parametrize(
    "args",
    ["status --start", "status --logout", "lastfm --check --start", "status --clipboard", "lastfm --check"],
)
def test_options_that_do_not_belong_together(ready: Service, args: str) -> None:
    assert ready.command(["auth", *args.split()])["error"]["exit_code"] == 2


def test_the_key_of_lastfm_is_never_readable_by_others(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not even until its rights are set: the file has them when it is made."""
    modes: list[object] = []
    monkeypatch.setattr(lastfm, "atomic_write_text", lambda path, text, mode=None: modes.append(mode))
    monkeypatch.setattr(Path, "chmod", lambda *_: None)
    monkeypatch.setattr(lastfm, "_stored", lambda cfg: {"pending_token": "t"})
    monkeypatch.setattr(lastfm, "require_secret", lambda name: "x")
    session = {"key": SECRET, "name": "me"}
    monkeypatch.setattr(lastfm, "call", lambda *_, **__: {"token": "t", "session": session})
    lastfm.start_auth(cfg)
    lastfm.finish_auth(cfg)
    assert modes == [0o600, 0o600]

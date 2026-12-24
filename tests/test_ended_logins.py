"""A login that has ended is told as one, but only when the service itself says so."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from musicctl.core.config import MusicConfig
from musicctl.errors import MusicctlError
from musicctl.services import ytm_push, ytmusic
from musicctl.services.ytmusic import PushState
from musicctl.sources.base import FetchRequest
from musicctl.sources.spotify import auth, fetch
from musicctl.sources.ytmusic import YouTubeMusicSource

ENDED = "The service no longer accepts this login."


@pytest.fixture
def logged_in(cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MusicConfig:
    """Both logins are saved, and nothing but the question for them gets an answer."""
    for module, name in ((ytmusic, "auth_file"), (auth, "token_file")):
        login = tmp_path / f"{name}.json"
        login.write_text("{}")
        monkeypatch.setattr(module, name, lambda *_, login=login: login)
    monkeypatch.setattr("musicctl.sources.ytmusic.auth_file", ytmusic.auth_file)
    monkeypatch.setattr(fetch, "token_file", auth.token_file, raising=False)
    monkeypatch.setattr(fetch, "fetch_with_spotdl_save", lambda *_: None)
    monkeypatch.setattr(fetch, "fetch_public", lambda *_: None)
    for module_name in ("services.ytmusic", "services.ytm_push", "sources.ytmusic"):
        monkeypatch.setattr(f"musicctl.{module_name}.run_json_helper", _fails)
    return cfg


def _fails(*_: object, what: str, **__: object) -> Any:
    raise MusicctlError(f"{what} failed: Server returned an error.")


def answers(monkeypatch: pytest.MonkeyPatch, answer: dict[str, str] | None) -> None:
    def check(_: MusicConfig) -> dict[str, str]:
        if answer is None:
            raise MusicctlError("no network")
        return answer

    monkeypatch.setattr(ytmusic, "check_auth", check)
    monkeypatch.setattr(fetch, "check_auth", check, raising=False)


def read(cfg: MusicConfig) -> object:
    return ytmusic.read_playlist(cfg, "Mix")


def sync(cfg: MusicConfig) -> object:
    return YouTubeMusicSource().fetch(cfg, FetchRequest(), cfg.state_dir)


def push(cfg: MusicConfig) -> object:
    login = ytmusic.auth_file(cfg)
    return ytm_push._send(cfg, PushState(cfg.state_dir), login, "Mix", "PRIVATE", ["a"], None)


@pytest.mark.parametrize("work", [read, sync, push])
@pytest.mark.parametrize(
    ("answer", "action"), [({"refused": ENDED}, "login_ytmusic"), ({"account": "ana"}, ""), (None, "")]
)
def test_youtube_music(
    logged_in: MusicConfig,
    monkeypatch: pytest.MonkeyPatch,
    work: Callable[[MusicConfig], object],
    answer: dict[str, str] | None,
    action: str,
) -> None:
    answers(monkeypatch, answer)
    with pytest.raises(MusicctlError) as failed:
        work(logged_in)
    assert failed.value.action == action
    assert str(failed.value) == ENDED if action else "Server returned an error" in str(failed.value)


@pytest.mark.parametrize(
    ("query", "answer", "told"),
    [
        ("saved", {"refused": ENDED}, True),
        ("all-user-playlists", {"refused": ENDED}, True),
        ("saved", {"account": "ana"}, False),
        ("saved", None, False),
        ("https://open.spotify.com/album/abc", {"refused": ENDED}, False),
    ],
)
def test_spotify(
    logged_in: MusicConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    query: str,
    answer: dict[str, str] | None,
    told: bool,
) -> None:
    answers(monkeypatch, answer)
    with caplog.at_level(logging.ERROR, "musicctl"):
        fetch.fetch_all("spotdl", logged_in, FetchRequest(queries=(query,)), logged_in.state_dir)
    actions = [getattr(record, "action", "") for record in caplog.records]
    assert ("login_spotify" in actions) == told and (ENDED in caplog.text) == told

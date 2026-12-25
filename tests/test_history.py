"""History providers, statistics and scrobbling (fake cliamp binary and fake HTTP servers)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.errors import MusicctlError
from musicctl.history import HISTORY, Play
from musicctl.history import lastfm as lastfm_mod
from musicctl.history import listenbrainz as lb_mod
from musicctl.history.scrobble import load_cursors, scrobble
from musicctl.history.stats import analyze, count_plays, played_files
from tests.conftest import executable
from tests.fakes import FakeServer

CLIAMP_PLAYS = [
    {
        "played_at": "2026-11-28T10:00:00Z",
        "path": "/x/Tracks/Alpha - One.mp3",
        "title": "Alpha - One",
        "duration_secs": 200,
    },
    {"played_at": "2026-11-28T11:00:00Z", "path": "", "title": "Beta, Gamma - Two", "duration_secs": 180},
    {
        "played_at": "2026-11-28T12:00:00Z",
        "path": "/x/Tracks/Alpha - One.mp3",
        "title": "Alpha - One",
        "duration_secs": 200,
    },
    {"played_at": "2026-11-28T12:05:00Z", "path": "", "title": "Jingle - Ad", "duration_secs": 10},
]


@pytest.fixture
def fake_cliamp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A `cliamp` executable on PATH that prints CLIAMP_PLAYS (newest first, like the real one)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    data = tmp_path / "plays.json"
    data.write_text(json.dumps(list(reversed(CLIAMP_PLAYS))))
    script = bindir / "cliamp"
    script.write_text(f"#!/bin/sh\ncat '{data}'\n")
    executable(script)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}/usr/bin:/bin")
    return data


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, 28, hour, minute, tzinfo=UTC)


def test_cliamp_provider_parses_and_filters(fake_cliamp: Path, cfg: MusicConfig) -> None:
    """The oldest comes first."""
    plays = HISTORY.get("cliamp").plays(cfg)
    assert [p.played_at for p in plays] == [at(10), at(11), at(12), at(12, 5)]
    assert (plays[1].artist, plays[1].title, plays[1].player) == ("Beta, Gamma", "Two", "cliamp")
    assert len(HISTORY.get("cliamp").plays(cfg, since=at(11))) == 2


def test_a_play_without_a_title_is_called_as_its_file(fake_cliamp: Path, cfg: MusicConfig) -> None:
    song = Path("Music", "Tracks", "Mira Vale - No. 5.mp3").absolute()
    fake_cliamp.write_text(json.dumps([{"played_at": "2026-11-28T10:00:00Z", "path": str(song)}]))
    [play] = HISTORY.get("cliamp").plays(cfg)
    assert (play.artist, play.title) == ("Mira Vale", "No. 5")


def test_analyze_and_plays_by_file(cfg: MusicConfig) -> None:
    """ "Beta, Gamma - Two" is another song."""
    plays = [
        Play.from_label(e["title"], at(i), e["path"], e["duration_secs"]) for i, e in enumerate(CLIAMP_PLAYS)
    ]
    stats = analyze(plays, top_n=2)
    assert stats.top_tracks == [("Alpha - One", 2), ("Beta, Gamma - Two", 1)]
    assert ("Gamma", 1) in analyze(plays).top_artists
    by_file = count_plays(plays, played_files(plays, cfg.tracks_dir))
    assert by_file["Alpha - One.mp3"].count == 2 and by_file["Alpha - One.mp3"].last_played == at(2)
    assert "Beta - Two.mp3" not in by_file


class RecordingTarget:
    name = "listenbrainz"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.batches: list[list[str]] = []

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        if self.fail:
            raise MusicctlError("server down")
        self.batches.append([p.title for p in plays])
        return len(plays)


def test_scrobble_submits_once_skips_short_and_retries_after_failure(
    fake_cliamp: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The jingle of ten seconds is not sent."""
    target = RecordingTarget(fail=True)
    monkeypatch.setitem(HISTORY._items, "listenbrainz", target)
    [failed] = scrobble(cfg, ["listenbrainz"])
    assert failed.error and failed.submitted == 0 and load_cursors(cfg) == {}
    target.fail = False
    [ok] = scrobble(cfg, ["listenbrainz"])
    assert target.batches == [["One", "Two", "One"]]
    assert ok.submitted == 3 and load_cursors(cfg)["listenbrainz"] == at(12)
    [again] = scrobble(cfg, ["listenbrainz"])
    assert again.pending == 0 and target.batches == [["One", "Two", "One"]]


def configure(sandbox: Path, extra: str) -> MusicConfig:
    path = sandbox / "config.toml"
    path.write_text(path.read_text() + extra, encoding="utf-8")
    return load_config(path)


def test_listenbrainz_submit_and_read(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_LISTENBRAINZ_TOKEN", "tok")
    cfg = configure(sandbox, f'\n[listenbrainz]\nuser = "me"\napi_url = "{url}"\n')
    server.routes[("GET", "/1/user/me/listens")] = {
        "payload": {
            "listens": [
                {
                    "listened_at": 1764324000,
                    "track_metadata": {
                        "artist_name": "Alpha",
                        "track_name": "One",
                        "additional_info": {"duration_ms": 200000},
                    },
                }
            ]
        }
    }
    [play] = HISTORY.get("listenbrainz").plays(cfg)
    assert (play.label, play.duration) == ("Alpha - One", 200)
    lb_mod.ListenBrainz().submit(cfg, [Play(at(10), "Alpha", "One", duration=200, player="cliamp")])
    post = next(r for r in server.requests if r[0] == "POST")
    assert post[3]["listen_type"] == "import"
    assert post[3]["payload"][0]["track_metadata"]["track_name"] == "One"
    assert post[3]["payload"][0]["listened_at"] == int(at(10).timestamp())


def test_a_play_that_listenbrainz_refuses_holds_back_no_other(
    sandbox: Path,
    fake: tuple[FakeServer, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_LISTENBRAINZ_TOKEN", "tok")
    cfg = configure(sandbox, f'\n[listenbrainz]\nuser = "me"\napi_url = "{url}"\n')
    asked = {"bad": "Two"}

    def sent() -> list[list[str]]:
        bodies = [request[3]["payload"] for request in server.requests]
        return [[listen["track_metadata"]["track_name"] for listen in body] for body in bodies]

    def answer(_query: object) -> dict[str, Any]:
        return {"__status__": 400} if asked["bad"] in sent()[-1] else {}

    server.routes[("POST", "/1/submit-listens")] = answer
    plays = [Play(at(10 + i), "Alpha", title) for i, title in enumerate(("One", "Two", "Three"))]
    assert lb_mod.ListenBrainz().submit(cfg, plays) == 2
    assert sent() == [["One", "Two", "Three"], ["One"], ["Two"], ["Three"]]
    assert "Alpha - Two" in caplog.text
    metadata = server.requests[0][3]["payload"][0]["track_metadata"]
    assert "duration_ms" not in metadata["additional_info"]
    server.routes[("POST", "/1/submit-listens")] = lambda _query: {"__status__": 400}
    with pytest.raises(MusicctlError, match="400"):
        lb_mod.ListenBrainz().submit(cfg, plays)


def test_a_history_of_one_play(monkeypatch: pytest.MonkeyPatch, sandbox: Path) -> None:
    cfg = configure(sandbox, '\n[lastfm]\nuser = "me"\n')
    only = {"name": "One", "artist": {"#text": "Alpha"}, "date": {"uts": "1764324000"}}
    monkeypatch.setattr(lastfm_mod, "call", lambda *_args, **_more: {"recenttracks": {"track": only}})
    assert [play.label for play in HISTORY.get("lastfm").plays(cfg)] == ["Alpha - One"]


def test_lastfm_signature_and_scrobble(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_LASTFM_API_KEY", "key")
    monkeypatch.setenv("MUSICCTL_LASTFM_API_SECRET", "secret")
    monkeypatch.setattr(lastfm_mod, "API", url + "/2.0/")
    cfg = configure(sandbox, '\n[lastfm]\nuser = "me"\n')
    assert (
        lastfm_mod.sign({"b": "2", "a": "1", "format": "json"}, "s")
        == __import__("hashlib").md5(b"a1b2s").hexdigest()
    )
    with pytest.raises(MusicctlError, match="not logged in"):
        lastfm_mod.LastFM().submit(cfg, [Play(at(10), "Alpha", "One")])
    lastfm_mod.session_path(cfg).parent.mkdir(parents=True, exist_ok=True)
    lastfm_mod.session_path(cfg).write_text(json.dumps({"key": "sk1", "name": "me"}))
    server.routes[("POST", "/2.0/")] = {"scrobbles": {"@attr": {"accepted": 1, "ignored": 0}}}
    assert lastfm_mod.LastFM().submit(cfg, [Play(at(10), "Alpha", "One", duration=200)]) == 1
    query: dict[str, Any] = server.requests[-1][3]
    assert (
        query["method"] == ["track.scrobble"] and query["sk"] == ["sk1"] and query["artist[0]"] == ["Alpha"]
    )
    assert "api_sig" in query and query["format"] == ["json"]
    lastfm_mod.LastFM().now_playing(cfg, Play(at(10), "Alpha", "One", duration=200))
    current: dict[str, Any] = server.requests[-1][3]
    assert (current["method"], current["track"]) == (["track.updateNowPlaying"], ["One"])
    assert "timestamp" not in current and "api_sig" in current


def test_history_and_stats_commands(
    fake_cliamp: Path, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The newest comes first. The times are local."""
    cfg = ["-c", str(sandbox / "config.toml")]
    assert main([*cfg, "history", "--source", "cliamp", "--json", "-l", "2"]) == 0
    out = json.loads(capsys.readouterr().out)["data"]
    assert [p["title"] for p in out["plays"]] == ["Ad", "One"]
    assert [p["file"] for p in out["plays"]] == [None, "Alpha - One.mp3"]
    played_at = datetime.fromisoformat(out["plays"][0]["played_at"])
    assert played_at.utcoffset() == played_at.replace(tzinfo=None).astimezone().utcoffset()
    assert main([*cfg, "stats", "--source", "cliamp", "--json"]) == 0
    stats = json.loads(capsys.readouterr().out)["data"]
    assert stats["total_plays"] == 4 and stats["top_tracks"][0] == {
        "track": "Alpha - One",
        "plays": 2,
        "file": "Alpha - One.mp3",
    }


def test_scrobble_without_targets_is_an_error(fake_cliamp: Path, sandbox: Path) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "scrobble"]) == 1
    assert main(["-c", str(sandbox / "config.toml"), "scrobble", "myspace"]) == 2


@pytest.mark.parametrize(
    ("target", "answer", "said", "action"),
    [
        (
            "lastfm",
            {"__status__": 403, "error": 9, "message": "Invalid session key"},
            "Your login at Last.fm has ended",
            "login_lastfm",
        ),
        ("lastfm", {"__status__": 403, "error": 26, "message": "Suspended API key"}, "Suspended", ""),
        ("listenbrainz", {"__status__": 401}, "does not accept your token", "set_secret"),
        ("listenbrainz", {"__status__": 400}, "HTTP 400", ""),
    ],
)
@pytest.mark.usefixtures("fake_cliamp")
def test_only_a_sure_word_says_that_a_login_has_ended(
    sandbox: Path,
    fake: tuple[FakeServer, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    target: str,
    answer: dict[str, Any],
    said: str,
    action: str,
) -> None:
    """The plays wait for the login."""
    server, url = fake
    for name in ("LASTFM_API_KEY", "LASTFM_API_SECRET", "LISTENBRAINZ_TOKEN"):
        monkeypatch.setenv(f"MUSICCTL_{name}", "k")
    monkeypatch.setattr(lastfm_mod, "API", url + "/2.0/")
    cfg = configure(sandbox, f'\n[listenbrainz]\nuser = "me"\napi_url = "{url}"\n[lastfm]\nuser = "me"\n')
    lastfm_mod.session_path(cfg).parent.mkdir(exist_ok=True)
    lastfm_mod.session_path(cfg).write_text(json.dumps({"key": "sk", "name": "me"}))
    server.routes[("POST", "/2.0/")] = server.routes[("POST", "/1/submit-listens")] = lambda _: dict(answer)
    capsys.readouterr()
    assert main(["-c", str(cfg.path), "--json", "scrobble", target]) == 1
    result = json.loads(capsys.readouterr().out)
    assert said in result["data"]["results"][0]["error"]
    assert result["meta"]["actions"] == ([action] if action else [])
    assert load_cursors(cfg) == {}

"""`config set/unset/show` and logins without a terminal."""

from __future__ import annotations

import io
import json
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.commands import auth as auth_command
from musicctl.core.secrets import redact
from musicctl.core.toml import set_key
from musicctl.history import lastfm
from musicctl.server import Service
from musicctl.services import ytmusic
from musicctl.services.ytm_login import ACCOUNT_COOKIE
from musicctl.sources.spotify import auth as spotify
from musicctl.sources.spotify.spotdl_cli import credentials
from tests.conftest import private
from tests.test_ytmusic import configure

CONFIG = """# mine
[sync]   # header
link_mode = 'hardlink'    # how # really
sync_delete = true

# about downloads
[download]
audio_providers = [
    "a#b",  # first
    "c",
]  # both
threads = 1
[[plugin.list]]
threads = 1

[smart."On Repeat"]
limit = 50
"""


@pytest.mark.parametrize(
    ("key", "value", "old", "new"),
    [
        (("sync", "link_mode"), "m3u", "'hardlink'    # how", '"m3u"    # how'),
        (("sync", "x"), 1, "sync_delete = true\n", "sync_delete = true\nx = 1\n"),
        (("sync", "sync_delete"), None, "sync_delete = true\n", ""),
        (("download", "threads"), True, "# both\nthreads = 1", "# both\nthreads = true"),
        (("smart", "On Repeat", "limit"), 5, "limit = 50", "limit = 5"),
        (("new", "a b"), ["x"], "limit = 50\n", 'limit = 50\n\n[new]\n"a b" = ["x"]\n'),
        (("top",), 1, "# mine\n", "# mine\ntop = 1\n"),
        (
            ("download", "audio_providers"),
            ["z"],
            '[\n    "a#b",  # first\n    "c",\n]  # both',
            '["z"]  # both',
        ),
    ],
)
def test_set_key_changes_only_its_setting(key: tuple[str, ...], value: Any, old: str, new: str) -> None:
    assert CONFIG.count(old) == 1
    changed = set_key(CONFIG, key, value)
    assert changed == CONFIG.replace(old, new)
    assert set_key(CONFIG.replace("\n", "\r\n"), key, value) == changed.replace("\n", "\r\n")


def test_set_key_refuses_what_it_cannot_do_safely() -> None:
    for key in (("plugin", "list", "threads"), ("sync", "link_mode", "x")):
        with pytest.raises(ValueError):
            set_key(CONFIG, key, 1)
    with pytest.raises(ValueError, match="has to be edited"):
        set_key("a = {b = 1}\n", ("a", "b"), 2)
    assert tomllib.loads(set_key("a.b = 1", ("a", "c"), 2)) == {"a": {"b": 1, "c": 2}}
    assert set_key("", ("a", "b"), 1) == "[a]\nb = 1\n"


def config_run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), "config", *args])


def test_config_set_follows_a_symlink_and_keeps_the_mode(sandbox: Path) -> None:
    real, link = sandbox / "config.toml", sandbox / "link.toml"
    real.chmod(0o600)
    link.symlink_to(real)
    before = real.read_text()
    assert main(["-c", str(link), "-n", "config", "set", "sync.link_mode", "symlink"]) == 0
    assert real.read_text() == before
    assert main(["-c", str(link), "config", "set", "sync.link_mode", "symlink"]) == 0
    assert link.is_symlink() and private(real)
    assert real.read_text() == before.replace('"hardlink"', '"symlink"')
    assert main(["-c", str(link), "config", "unset", "sync.link_mode"]) == 0
    assert "link_mode" not in real.read_text()
    assert not list(sandbox.glob(".*tmp"))


@pytest.mark.parametrize(
    ("key", "value", "stored"),
    [
        ("download.bitrate", "192", "192"),
        ("sync.sync_delete", "false", False),
        ("ytmusic.playlists", '["PL1"]', ["PL1"]),
        ("sinks.ytmusic.playlists", "Liked", None),
        ("sync.sync_delete", "yes", None),
        ("plugin.mode", "no", None),
        ("plugin.mode", '"no"', "no"),
        ("plugin.day", "1979-01-01", None),
        ("plugin.x", "1\ny = 2", "1\ny = 2"),
        ("sync", "x", None),
        ("a b", "x", None),
        ('smart."On Repeat".limit', "5", 5),
        ("smart.X.nope", "5", None),
        ("paths", "x", None),
        ("recommend.dailysize", "5", None),
        ("recomend.daily_size", "5", None),
        ("foo", "1", None),
        ("sinks.mine.enabled", "true", True),
    ],
)
def test_config_set_checks_the_value(sandbox: Path, key: str, value: str, stored: Any) -> None:
    before = (sandbox / "config.toml").read_text()
    assert config_run(sandbox, "set", key, value) == (2 if stored is None else 0)
    text = (sandbox / "config.toml").read_text()
    if stored is None:
        assert text == before
        return
    node: Any = tomllib.loads(text)
    for part in key.replace('"', "").split("."):
        node = node[part]
    assert node == stored and type(node) is type(stored)


@pytest.mark.parametrize("key", ["recommend.dailysize", "recomend.daily_size"])
def test_a_misspelled_setting_names_the_right_one(
    sandbox: Path, key: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert config_run(sandbox, "set", key, "5") == 2
    assert "did you mean 'recommend.daily_size'?" in capsys.readouterr().err


def test_config_set_refuses_secrets_without_printing_them(
    sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = (sandbox / "config.toml").read_text()
    for key, value in (
        ("spotify.client_secret", "hunter2"),
        ("sinks.subsonic.password", "hunter2"),
        ("sinks.subsonic.url", "http://me:hunter2@host"),
        ("download.extra_args", '["--client-secret", "hunter2"]'),
    ):
        assert config_run(sandbox, "set", key, value) == 2
    shown = capsys.readouterr()
    assert "hunter2" not in shown.out + shown.err and "musicctl config secret" in shown.err
    assert (sandbox / "config.toml").read_text() == before


def test_config_show_hides_secrets_everywhere(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure(
        sandbox,
        '\n[spotify]\nclient_id = "id"\nclient_secret = "hunter2"\n'
        '[download]\nextra_args = ["--client-secret", "hunter2", "--password=hunter2", "--x", "y"]\n'
        '[sinks.subsonic]\nurl = "http://me:hunter2@host/"\n[smart."Secret Songs"]\nlimit = 5\n',
    )
    for flags in ([], ["--json"]):
        assert main(["-c", str(sandbox / "config.toml"), *flags, "config", "show"]) == 0
    printed = capsys.readouterr().out
    answer = Service(sandbox / "config.toml").command(["config", "show"])
    assert "hunter2" not in printed + json.dumps(answer)
    data = answer["data"]
    assert data["spotify"] == {"client_id": "id", "client_secret": "***"}
    assert data["download"]["extra_args"] == ["--client-secret", "***", "--password=***", "--x", "y"]
    assert data["sinks"]["subsonic"]["url"] == "http://***@host/"
    assert data["smart"] == {"Secret Songs": {"limit": 5}}
    assert redact({"token": ""}) == {"token": ""}


def test_spotify_secret_may_be_in_the_secrets_file(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = configure(sandbox, '\n[spotify]\nclient_id = "id"\n')
    monkeypatch.setenv("MUSICCTL_SPOTIFY_CLIENT_SECRET", "s")
    assert credentials(cfg) == ("id", "s")


def test_logins_without_a_terminal(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    service = Service(sandbox / "config.toml")
    sent: list[tuple[list[str], str]] = []

    def fake_run(cmd: list[str], input: str, capture_output: bool) -> subprocess.CompletedProcess[str]:
        sent.append((cmd, input))
        bad = "bad" in input
        return subprocess.CompletedProcess(
            cmd, int(bad), '"https://accounts"', "x\nno cookie\n" if bad else ""
        )

    asked: list[str] = []
    monkeypatch.setattr(ytmusic, "run_json_helper", lambda _, *args, **__: asked.extend(args) or {})
    monkeypatch.setattr(spotify, "spotdl_python", lambda: "python")
    monkeypatch.setattr(auth_command, "find_spotdl", lambda: "spotdl")
    monkeypatch.setattr(spotify.jobs, "run", fake_run)
    monkeypatch.setattr(lastfm, "start_auth", lambda cfg: "https://last.fm")
    monkeypatch.setattr(lastfm, "finish_auth", lambda cfg: "me")

    def auth(*args: str) -> Any:
        answer = service.command(["auth", *args])
        return answer["data"] or answer["error"]

    assert auth("lastfm", "--start")["url"] == "https://last.fm"
    assert auth("lastfm", "--finish") == {"user": "me"}
    assert set(auth("ytmusic", "--start")) == {"instructions"}
    assert auth("spotify", "--start")["url"] == "https://accounts"
    login = f"cookie: {ACCOUNT_COOKIE}=hunter2"
    assert auth("ytmusic", "--finish", login) == {"ok": True}
    assert auth("spotify", "--finish", "http://127.0.0.1:9900/?code=hunter2") == {"ok": True}
    assert "hunter2" in sent[-1][1] and not any("hunter2" in arg for cmd, _ in sent for arg in cmd)
    assert asked and not any("hunter2" in arg for arg in asked)
    assert "no cookie" in auth("ytmusic", "--finish", "bad")["message"]
    assert "code=" in auth("spotify", "--finish", "nonsense")["message"]
    assert "Nothing to finish with" in auth("ytmusic", "--finish")["message"]
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{login}-of-stdin\n"))
    assert auth("ytmusic", "--finish") == {"ok": True}
    assert "hunter2-of-stdin" in ytmusic.auth_file(service.app().cfg).read_text(encoding="utf-8")

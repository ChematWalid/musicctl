"""Keys and passwords are saved, and never shown: not in an output, an error, a log, an event or `activity`."""

from __future__ import annotations

import io
import json
import logging
import subprocess
import sys
import threading
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.commands import config_secret
from musicctl.core.config import MusicConfig
from musicctl.core.secrets import SECRETS, SECRETS_PATH, env_name, get_secret
from musicctl.server import RpcServer, Service
from musicctl.settings import secrets
from tests.conftest import private
from tests.test_serve import call, post

MARKER = "hunter2Zx9"
KEY = "lastfm.api_key"
VARIABLE = env_name(KEY)
COMMENTED = """# mine
[lastfm]  # both
api_secret = "old one"  # keep

[listenbrainz]
token = "other"
"""


def saved() -> Path:
    return Path(SECRETS_PATH).expanduser()


def write(text: str) -> None:
    saved().parent.mkdir(parents=True, exist_ok=True)
    saved().write_text(text, encoding="utf-8")


def give(monkeypatch: pytest.MonkeyPatch, data: bytes) -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data), encoding="utf-8"))


def run(sandbox: Path, *args: str) -> int:
    """A program of its own begins with new input: what `give` gave is used up afterwards."""
    try:
        return main(["-c", str(sandbox / "config.toml"), "config", "secret", *args])
    finally:
        if isinstance(sys.stdin, io.TextIOWrapper):
            sys.stdin = io.StringIO()


@pytest.fixture
def server(sandbox: Path) -> Iterator[RpcServer]:
    rpc = RpcServer(Service(sandbox / "config.toml"))
    threading.Thread(target=rpc.serve_forever, daemon=True).start()
    yield rpc
    rpc.service.close()
    rpc.shutdown()
    rpc.server_close()


def test_it_is_saved_from_standard_input_and_removed_again(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for data in (f"{MARKER}\n", f"{MARKER}\r\n", MARKER, f"\ufeff{MARKER}\r\n"):
        give(monkeypatch, data.encode())
        assert run(sandbox, KEY) == 0 and get_secret(KEY) == MARKER
    assert private(saved())
    assert "Saved: Last.fm API key.\n  musicctl auth lastfm" in capsys.readouterr().out
    assert run(sandbox, KEY, "--clear") == 0 and get_secret(KEY) is None
    assert run(sandbox, KEY, "--clear") == 0


def test_the_other_keys_and_the_comments_stay(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(COMMENTED)
    saved().chmod(0o644)
    give(monkeypatch, MARKER.encode())
    assert run(sandbox, KEY) == 0
    text = saved().read_text(encoding="utf-8")
    assert tomllib.loads(text) == {
        "lastfm": {"api_secret": "old one", "api_key": MARKER},
        "listenbrainz": {"token": "other"},
    }
    assert all(line in text for line in COMMENTED.splitlines()) and private(saved())
    assert run(sandbox, KEY, "--clear") == 0
    assert saved().read_text(encoding="utf-8") == COMMENTED


def test_a_file_that_an_editor_on_windows_marked_is_read_and_changed(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write("\ufeff" + COMMENTED)
    assert get_secret("lastfm.api_secret") == "old one"
    give(monkeypatch, MARKER.encode())
    assert run(sandbox, KEY) == 0
    assert get_secret(KEY) == MARKER and get_secret("lastfm.api_secret") == "old one"


@pytest.mark.parametrize("value", ['a"b\\c', "with space ", "é#=[x]", "'" * 3])
def test_a_value_comes_back_as_it_was(sandbox: Path, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    give(monkeypatch, value.encode())
    assert run(sandbox, "subsonic.password") == 0 and get_secret("subsonic.password") == value


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\n",
        b"   \n",
        f"{MARKER}\n{MARKER}".encode(),
        f"{MARKER}\0".encode(),
        MARKER.encode() + b"\xff",
        MARKER.encode() * 2000,
    ],
)
def test_what_cannot_be_one_changes_nothing(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], data: bytes
) -> None:
    write(COMMENTED)
    give(monkeypatch, data)
    assert run(sandbox, KEY) == 2
    assert saved().read_text(encoding="utf-8") == COMMENTED
    shown = capsys.readouterr()
    assert "Nothing was changed" in shown.err and MARKER not in shown.out + shown.err


def test_a_dry_run_saves_nothing(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    give(monkeypatch, MARKER.encode())
    assert run(sandbox, KEY, "-n") == 0 and not saved().exists()


@pytest.mark.parametrize("text", ["[lastfm\n", 'lastfm = "x"\n', f'a = "{MARKER}\n', "lastfm = {x = 1}\n"])
def test_a_file_that_cannot_be_changed_stays_and_is_not_shown(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    write(text)
    give(monkeypatch, MARKER.encode())
    assert run(sandbox, KEY, "-v") == 2 and saved().read_text(encoding="utf-8") == text
    assert run(sandbox, "-v") == 0
    shown = capsys.readouterr()
    assert MARKER not in shown.out + shown.err and "secrets.toml" in shown.err


def test_the_prompt_hides_it_or_does_not_ask(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr("sys.stdin", Terminal(f"{MARKER}\n"))
    monkeypatch.setattr(config_secret, "getpass", lambda prompt: MARKER)
    assert run(sandbox, KEY) == 0 and get_secret(KEY) == MARKER
    assert run(sandbox, KEY, "--clear") == 0

    def shows(prompt: str) -> str:
        config_secret.warnings.warn("shown", config_secret.GetPassWarning, stacklevel=2)
        return MARKER

    monkeypatch.setattr(config_secret, "getpass", shows)
    assert run(sandbox, KEY) == 2 and not get_secret(KEY)
    shown = capsys.readouterr()
    assert "cannot hide" in shown.err and MARKER not in shown.out + shown.err


ARGUMENTS = [
    ["config", "secret", KEY, MARKER],
    ["config", "secret", KEY, "my", MARKER, "word"],
    ["config", "secret", KEY, f"-{MARKER}"],
    ["config", "secret", KEY, f"--{MARKER}"],
    ["config", "secret", KEY, "--", MARKER],
    ["config", "secret", MARKER],
    ["config", "secret", f"{KEY}={MARKER}"],
    ["config", f"secret={MARKER}"],
    ["config", "secret", KEY, f"--clear={MARKER}"],
    ["config", "secret", KEY, "--lock-timeout", MARKER],
    ["-n", "config", "secret", KEY, MARKER, "--json"],
    ["config", "set", f"{KEY}={MARKER}", "x"],
    [f"config secret {KEY} {MARKER}"],
    [f"list ; config secret {KEY} {MARKER}"],
    ["query", "config", "secret", KEY, f"-{MARKER}"],
    ["from", "Mix", ";", "config", "secret", KEY, MARKER],
    [f"list Mix ; 'config' --lock-timeout 5 'secret' {KEY} {MARKER}"],
    [f"list Mix\nconfig secret {KEY} {MARKER}"],
    ["query", "--", f"config secret {KEY} '{MARKER}"],
]


@pytest.mark.parametrize("args", ARGUMENTS, ids=lambda args: " ".join(args).replace(MARKER, "VALUE"))
def test_a_value_as_an_argument_is_refused_and_not_repeated(
    sandbox: Path,
    cfg: MusicConfig,
    server: RpcServer,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    args: list[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    config = ["-c", str(sandbox / "config.toml"), "-v"]
    assert main([*config, *args]) == 2
    answers = [post(server, {"jsonrpc": "2.0", "id": 1, "method": "command", "params": {"args": args}})]
    job = call(server, "start", args=args)["job"]
    server.service._jobs[job].thread.join(10)  # type: ignore[union-attr]
    answers.append(call(server, "jobs"))
    shown = capsys.readouterr()
    assert MARKER not in shown.out + shown.err + caplog.text + json.dumps(answers)
    assert not saved().exists()
    log = cfg.state_dir / "activity.jsonl"
    assert not log.exists() or MARKER not in log.read_text(encoding="utf-8")


def test_other_uses_of_the_words_are_not_refused(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = str(sandbox / "config.toml")
    assert main(["-c", config, "search", "config", "secret", "song"]) == 1
    assert main(["-c", config, "--json", "config", "secret"]) == 0
    assert "no argument" not in capsys.readouterr().err
    with pytest.raises(SystemExit) as help_shown:
        main(["config", "secret", "--help"])
    assert help_shown.value.code == 0


def test_the_list_says_what_counts(
    sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def rows() -> dict[str, dict[str, Any]]:
        capsys.readouterr()
        assert run(sandbox, "--json") == 0
        return {row["key"]: row for row in json.loads(capsys.readouterr().out)["data"]["secrets"]}

    assert list(rows()) == list(SECRETS) and not any(row["set"] or row["note"] for row in rows().values())
    config = sandbox / "config.toml"
    more = '\n[spotify]\nclient_secret = "x"\n[lastfm]\napi_key = "x"\n'
    config.write_text(config.read_text(encoding="utf-8") + more, encoding="utf-8")
    assert rows()["spotify.client_secret"]["origin"] == "config" and rows()[KEY]["origin"] == ""
    monkeypatch.setenv(VARIABLE, "x")
    row = rows()[KEY]
    assert (row["origin"], row["in_file"]) == ("environment", False) and VARIABLE in row["note"]
    give(monkeypatch, MARKER.encode())
    assert run(sandbox, KEY) == 0
    assert f"{VARIABLE} is set in the environment, and counts before" in capsys.readouterr().out
    assert rows()[KEY]["in_file"] and rows()[KEY]["origin"] == "environment"
    assert run(sandbox) == 0 and MARKER not in capsys.readouterr().out


@pytest.mark.parametrize("data", [f'a = "{MARKER}\n'.encode(), MARKER.encode() + b"\xff"])
def test_a_damaged_file_leaves_the_settings_to_be_seen(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], data: bytes
) -> None:
    write("")
    saved().write_bytes(data)
    monkeypatch.setenv(VARIABLE, "x")
    assert main(["-c", str(sandbox / "config.toml"), "--json", "config", "options"]) == 0
    shown = capsys.readouterr()
    found = json.loads(shown.out)["data"]
    rows = {row["key"]: row for row in found["secrets"]}
    assert found["settings"] and all("secrets.toml is damaged" in row["note"] for row in rows.values())
    assert (rows[KEY]["set"], rows[KEY]["origin"]) == (True, "environment")
    assert (rows["jellyfin.token"]["set"], rows["jellyfin.token"]["origin"]) == (None, "")
    assert run(sandbox) == 0 and "unknown" in capsys.readouterr().out
    assert MARKER not in shown.out + shown.err and saved().read_bytes() == data


def test_the_server_saves_and_removes_one(server: RpcServer, monkeypatch: pytest.MonkeyPatch) -> None:
    row = call(server, "secret", key=KEY, value=f"{MARKER}\n")
    assert (row["set"], row["origin"], row["in_file"], get_secret(KEY)) == (True, "file", True, MARKER)
    monkeypatch.setenv(VARIABLE, "x")
    row = call(server, "secret", key=KEY, value=f"{MARKER}2")
    assert row["origin"] == "environment" and row["in_file"] and "counts before" in row["note"]
    monkeypatch.delenv(VARIABLE)
    assert get_secret(KEY) == f"{MARKER}2"
    assert not call(server, "secret", key=KEY, clear=True)["set"] and get_secret(KEY) is None


@pytest.mark.parametrize(
    "params",
    [
        {"key": KEY, "value": [MARKER]},
        {"key": KEY, "value": {MARKER: MARKER}},
        {"key": KEY, "value": 12345678},
        {"key": MARKER, "value": MARKER},
        {"key": [MARKER], "value": MARKER},
        {"key": KEY, "value": MARKER, "clear": True},
        {"key": KEY, "value": MARKER, MARKER: 1},
        {"key": KEY, "value": MARKER, "clear": MARKER},
        {"value": MARKER},
        {"key": KEY, "value": f"{MARKER}\n{MARKER}"},
        {"key": KEY, "value": f"{MARKER}\ud800"},
        {"key": KEY, "value": "   "},
        {"key": KEY, "value": ""},
        {"key": KEY},
        [KEY, MARKER],
    ],
)
def test_the_server_refuses_without_repeating(
    server: RpcServer, params: Any, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    status, reply = post(server, {"jsonrpc": "2.0", "id": 1, "method": "secret", "params": params})
    assert status == 200 and reply["error"]["code"] == -32602 and not saved().exists()
    shown = capsys.readouterr()
    everything = json.dumps(reply) + shown.out + shown.err + caplog.text
    assert MARKER not in everything and "12345678" not in everything


def test_a_body_that_is_no_json_is_not_repeated(
    server: RpcServer, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    broken = f'{{"jsonrpc": "2.0", "id": 1, "method": "secret", "params": {{"value": "{MARKER}'
    reply = post(server, broken.encode())[1]
    shown = capsys.readouterr()
    assert reply["error"]["code"] == -32700
    assert MARKER not in json.dumps(reply) + shown.out + shown.err + caplog.text


def test_a_file_that_cannot_be_written_is_an_answer(
    server: RpcServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def full(path: Path, data: bytes, mode: int, lasting: bool) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(secrets, "atomic_write_bytes", full)
    error = call(server, "secret", key=KEY, value=MARKER)
    assert "cannot be written: No space left on device" in error["message"]
    assert MARKER not in json.dumps(error) + capsys.readouterr().err


def test_a_marker_is_nowhere_but_in_the_file(
    sandbox: Path, cfg: MusicConfig, server: RpcServer, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Real processes, everything they print at the highest level, all events, and every file that is written."""
    events = server.service.hub.subscribe()
    heard: list[Any] = []
    command = [sys.executable, "-m", "musicctl", "-c", str(sandbox / "config.toml"), "-v"]
    printed = b""
    backup = tmp_path_factory.mktemp("backup") / "all.zip"
    for args, given in (
        (["config", "secret", KEY], MARKER),
        (["config", "secret", KEY, "--json"], MARKER),
        (["config", "secret"], ""),
        (["config", "options"], ""),
        (["config", "show"], ""),
        (["doctor"], ""),
        (["auth", "status"], ""),
        (["playlist", "create", "Mix"], ""),
        (["backup", "-o", str(backup)], ""),
        (["activity", "--json"], ""),
    ):
        done = subprocess.run(
            [*command, *args], input=given.encode(), capture_output=True, check=False, timeout=60
        )
        printed += done.stdout + done.stderr
    answers = [
        call(server, "secret", key="subsonic.password", value=MARKER),
        call(server, "command", args=["playlist", "create", "Other"]),
        call(server, "command", args=["config", "options"]),
        call(server, "command", args=["activity"]),
        call(server, "jobs"),
    ]
    while not events.empty():
        heard.append(events.get_nowait())
    assert get_secret(KEY) == get_secret("subsonic.password") == MARKER
    assert MARKER not in printed.decode() + json.dumps([answers, heard], default=str)
    assert b"Traceback" not in printed
    home = saved().parents[2]
    files = [p for root in (sandbox, home, backup.parent) for p in root.rglob("*") if p.is_file()]
    assert backup in files and (cfg.state_dir / "activity.jsonl") in files
    assert {p for p in files if MARKER.encode() in p.read_bytes()} == {saved()}
    assert "secret" not in (cfg.state_dir / "activity.jsonl").read_text(encoding="utf-8")

"""The JSON-RPC daemon: protocol, protection against web pages, warm data and refusals."""

from __future__ import annotations

import http.client
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.commands import COMMANDS
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.lock import library_lock
from musicctl.server import MAX_REQUEST_BYTES, RpcServer, Service
from musicctl.services.names import Names, names_of
from musicctl.smart.context import EvalContext
from tests.conftest import on_linux, private, wait_for

JSON = {"Content-Type": "application/json"}
MARKER = "hunter2"


@pytest.fixture
def server(sandbox: Path) -> Iterator[RpcServer]:
    """A running server for the sandbox library, with playlist Mix (Alpha, Beta)."""
    config = str(sandbox / "config.toml")
    tracks = sandbox / "Tracks"
    for name in ("Alpha - One", "Beta - Two"):
        assert main(["-c", config, "-q", "add", str(tracks / f"{name}.mp3"), "-p", "Mix"]) == 0
    rpc = RpcServer(Service(sandbox / "config.toml"))
    threading.Thread(target=rpc.serve_forever, daemon=True).start()
    yield rpc
    rpc.service.close()
    rpc.shutdown()
    rpc.server_close()


def post(server: RpcServer, body: Any, headers: dict[str, str] | None = None) -> tuple[int, Any]:
    """Status and decoded body; `headers` replace the correct ones."""
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
    sent = JSON | {"Authorization": f"Bearer {server.token}"} | (headers or {})
    connection.request("POST", "/", data, sent)
    response = connection.getresponse()
    assert not [h for h in response.headers if h.lower().startswith("access-control")]
    raw = response.read()
    connection.close()
    return response.status, json.loads(raw) if raw else None


def call(server: RpcServer, method: str, **params: Any) -> Any:
    status, reply = post(server, {"jsonrpc": "2.0", "id": 7, "method": method, "params": params})
    assert (status, reply["jsonrpc"], reply["id"]) == (200, "2.0", 7)
    return reply.get("result", reply.get("error"))


def labels(envelope: dict[str, Any]) -> list[str]:
    assert envelope["ok"], envelope
    return [t["label"] for t in envelope["data"]["tracks"]]


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"Authorization": "Bearer wrong"}, 401),
        ({"Authorization": ""}, 401),
        ({"Authorization": "Bearer é"}, 401),
        ({"Origin": "https://evil.example"}, 403),
        ({"Origin": "null"}, 403),
        ({"Host": "evil.example:8765"}, 403),
        ({"Host": "127.0.0.1.evil.example"}, 403),
        ({"Content-Type": "text/plain"}, 415),
        ({"Content-Length": str(MAX_REQUEST_BYTES + 1)}, 413),
        ({"Content-Length": "-1"}, 411),
        ({"Host": "localhost:1"}, 200),
        ({"Host": "[::1]:1"}, 200),
    ],
)
def test_requests_a_web_page_could_send_are_refused(
    server: RpcServer, headers: dict[str, str], status: int
) -> None:
    encoded = {k: v.encode() for k, v in headers.items()}
    assert post(server, {"jsonrpc": "2.0", "id": 1, "method": "capabilities"}, encoded)[0] == status  # type: ignore[arg-type]


def test_other_http_methods_do_nothing(server: RpcServer) -> None:
    for method, status in (("GET", 404), ("OPTIONS", 501)):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
        connection.request(method, "/", headers={"Authorization": f"Bearer {server.token}"})
        response = connection.getresponse()
        assert response.status == status and "Access-Control-Allow-Origin" not in response.headers
        connection.close()


def test_what_is_no_request_is_not_repeated(server: RpcServer, caplog: pytest.LogCaptureFixture) -> None:
    """The rest of a body that is longer than its Content-Length is taken for the next request."""
    caplog.set_level(logging.DEBUG)
    for rest in (MARKER, f"{MARKER} / HTTP/1.1", f"GET /{MARKER} HTTP/9.9", f"GET /{MARKER} HTTP/1.1\r\n"):
        head = f"POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {server.token}\r\n"
        head += "Content-Type: application/json\r\nContent-Length: 1\r\n\r\n"
        with socket.create_connection(("127.0.0.1", server.server_port), timeout=20) as connection:
            connection.sendall(f"{head}{{{rest}\r\n\r\n".encode())
            connection.shutdown(socket.SHUT_WR)
            answer = connection.makefile("rb").read().decode()
        assert "Invalid JSON" in answer and answer.count("HTTP/1.1") + answer.count("Error") > 1, answer
        assert MARKER not in answer
    assert "serve: 400" in caplog.text and MARKER not in caplog.text


def test_json_rpc_errors_batches_and_notifications(server: RpcServer) -> None:
    ping = {"jsonrpc": "2.0", "method": "command", "params": {"args": ["list"]}}
    assert post(server, b"{")[1]["error"]["code"] == -32700
    assert post(server, b"[" * 200_000)[1]["error"]["code"] == -32700
    for bad in ([], 1, {"id": 1, "method": "query"}, {"jsonrpc": "2.0", "id": [], "method": "query"}):
        assert post(server, bad)[1]["error"]["code"] == -32600
    assert call(server, "nope")["code"] == -32601
    for params in ({}, {"pipeline": 1}, {"pipeline": "list", "x": 1}, {"pipeline": "list", "dry_run": "no"}):
        assert call(server, "query", **params)["code"] == -32602
    assert call(server, "command", args=[1])["code"] == -32602
    assert post(server, ping) == (204, None)
    replies = post(server, [ping, ping | {"id": "a"}, ping | {"id": None}, 5])[1]
    assert [r["id"] for r in replies] == ["a", None, None] and "error" in replies[2]


def test_command_returns_what_json_mode_prints(
    server: RpcServer, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for args, code in ((["list", "Mix"], 0), (["list", "--where", "artist:beta"], 0), (["list", "No"], 2)):
        capsys.readouterr()
        assert main(["-c", str(sandbox / "config.toml"), "--json", *args]) == code
        assert call(server, "command", args=args) == json.loads(capsys.readouterr().out)
    config = call(server, "command", args=["config", "path"])
    assert config["data"]["path"] == str(sandbox / "config.toml")


def test_usage_errors_do_not_end_the_server(server: RpcServer) -> None:
    for args in (["list", "--nope"], ["nope"], [], ["--help"], ["query", "list --help"], ["-c", "x", "list"]):
        reply = call(server, "command", args=args)
        assert (reply["ok"], reply["error"]["exit_code"]) == (False, 2)
    assert labels(call(server, "query", pipeline="list Mix")) == ["Alpha - One", "Beta - Two"]


def test_interactive_commands_and_stages_are_refused_before_anything_runs(server: RpcServer) -> None:
    for args in (
        ["play", "Mix"],
        ["browse"],
        ["lyrics"],
        ["config", "edit"],
        ["serve"],
        ["watch"],
        ["auth", "lastfm"],
        ["auth", "spotify"],
    ):
        assert "needs a terminal" in call(server, "command", args=args)["error"]["message"]
    for pipeline in ("list Mix | add Copy | play", "add Copy (browse)"):
        assert "needs a terminal" in call(server, "query", pipeline=pipeline)["error"]["message"]
    assert not call(server, "command", args=["list", "Copy"])["ok"]


def test_capabilities_describe_everything(server: RpcServer) -> None:
    found = call(server, "capabilities")
    assert set(found["methods"]) == {
        "capabilities",
        "query",
        "command",
        "start",
        "cancel",
        "jobs",
        "secret",
        "phone_password",
    }
    assert set(found["commands"]) == set(COMMANDS.names())
    assert found["commands"]["lyrics"]["refused"] == ["live"]
    assert found["stages"]["play"]["refused"] and not found["stages"]["add"]["refused"]
    assert found["stages"]["limit"]["usage"] == "limit N"
    assert "genre" in found["fields"]


def test_warm_data_follows_files_playlists_lyrics_and_config(server: RpcServer, sandbox: Path) -> None:
    """Another process changes the playlist. Without its config it must not switch to the default library."""
    tracks, config = sandbox / "Tracks", sandbox / "config.toml"
    assert labels(call(server, "query", pipeline="search gamma")) == ["Gamma - Three"]
    (tracks / "Gamma - Three.mp3").rename(tracks / "Gamma - Five.mp3")
    assert labels(call(server, "query", pipeline="search gamma")) == ["Gamma - Five"]
    (tracks / "Gamma - Five.lrc").write_text("[00:01.00]hello old friend\n", encoding="utf-8")
    assert labels(call(server, "query", pipeline='library | where lyrics:"old friend"')) == ["Gamma - Five"]
    assert main(["-c", str(config), "-q", "rm", "Mix", "1"]) == 0
    assert labels(call(server, "query", pipeline="library | where playlist:Mix")) == ["Beta - Two"]
    (sandbox / "Other").mkdir()
    config.write_text(config.read_text().replace(tracks.as_posix(), (sandbox / "Other").as_posix()))
    assert labels(call(server, "query", pipeline="library")) == []
    (sandbox / "Other" / "Zeta - Six.mp3").write_bytes(b"ID3")
    config.unlink()
    assert labels(call(server, "query", pipeline="library")) == ["Zeta - Six"]


def test_unchanged_library_is_not_read_again(server: RpcServer, monkeypatch: pytest.MonkeyPatch) -> None:
    call(server, "query", pipeline="library")
    monkeypatch.setattr("musicctl.smart.tags.TagCache.scan", lambda *a: pytest.fail("read again"))
    assert len(labels(call(server, "query", pipeline="library"))) == 4


def test_only_a_search_reads_the_names_and_only_once(
    server: RpcServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    read: list[EvalContext] = []

    def counted(ctx: EvalContext) -> Names:
        read.append(ctx)
        return names_of(ctx)

    monkeypatch.setattr("musicctl.services.names.names_of", counted)
    assert call(server, "command", args=["home"])["ok"]
    call(server, "query", pipeline="library")
    assert read == []
    for words in ("gamma", "gmama", "gamma"):
        assert call(server, "command", args=["search", "--group", words])["ok"]
    assert len(read) == 1


def test_writes_wait_for_the_library_lock(server: RpcServer, cfg: MusicConfig) -> None:
    args = ["--lock-timeout", "0", "query", "list Mix | add Copy"]
    with library_lock(cfg.state_dir):
        assert call(server, "command", args=args)["error"]["exit_code"] == 3
        assert call(server, "query", pipeline="list Mix | add Copy", dry_run=True)["ok"]
    assert call(server, "command", args=args)["ok"]


def test_concurrent_writes_and_reads_lose_nothing(server: RpcServer) -> None:
    """Each failure names its own playlist: errors of parallel requests do not mix."""
    replies: list[Any] = []

    def work(i: int) -> None:
        replies.append(call(server, "query", pipeline=f"list Mix | add New{i % 3}", refresh=False))
        replies.append(call(server, "query", pipeline="search alpha"))
        replies.append(call(server, "command", args=["list", f"missing{i}"]))

    threads = [threading.Thread(target=work, args=(i,)) for i in range(9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(replies) == 27
    failed = [r["error"]["message"] for r in replies if not r["ok"]]
    assert sorted(m.replace("\\", "/").rsplit("/", 1)[1] for m in failed) == [
        f"missing{i}.m3u8" for i in range(9)
    ]
    for i in range(3):
        assert labels(call(server, "query", pipeline=f"list New{i}")) == ["Alpha - One", "Beta - Two"]


@on_linux("Windows has no SIGTERM: there --with-stdin ends the server, see below")
def test_serve_command_publishes_a_private_token_and_stops_cleanly(sandbox: Path) -> None:
    """`-n` applies to every request."""
    state = sandbox / "state" / "serve.json"
    proc = subprocess.Popen(
        [sys.executable, "-m", "musicctl", "-c", str(sandbox / "config.toml"), "-n", "serve", "--port", "0"],
        env={**os.environ, "PATH": "/usr/bin:/bin"},
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        wait_for(state.is_file, alive=lambda: proc.poll() is None)
        assert private(state)
        info = json.loads(state.read_text())
        host, _, port = info["url"].removeprefix("http://").rstrip("/").partition(":")
        assert host == "127.0.0.1"
        connection = http.client.HTTPConnection(host, int(port), timeout=20)
        body = {"jsonrpc": "2.0", "id": 1, "method": "query", "params": {"pipeline": "library | add All"}}
        connection.request("POST", "/", json.dumps(body), JSON | {"Authorization": f"Bearer {info['token']}"})
        result = json.loads(connection.getresponse().read())["result"]
        assert result["ok"] and result["meta"]["dry_run"]
        assert not (sandbox / "Playlists" / "All.m3u8").exists()
    finally:
        proc.send_signal(signal.SIGTERM)
    _, errors = proc.communicate(timeout=20)
    assert proc.returncode == 0 and not state.exists()
    assert info["token"] not in errors


def test_a_new_user_without_a_config_file_gets_a_server(tmp_path: Path) -> None:
    """The window starts it before the guide has made the file."""
    homes = dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"), str(tmp_path))
    env = {name: value for name, value in os.environ.items() if not name.startswith("XDG_")} | homes
    command = [sys.executable, "-m", "musicctl", "serve", "--port", "0", "--with-stdin"]
    done = subprocess.run(command, env=env, input=b"", capture_output=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr


@on_linux("Windows has no files that wait for a writer")
def test_the_server_can_be_reached_while_the_library_is_read(sandbox: Path) -> None:
    """Who reads the pipe waits until somebody writes, and the other way round."""
    state, song = sandbox / "state" / "serve.json", sandbox / "Tracks" / "Slow - Disk.mp3"
    os.mkfifo(song)
    proc = subprocess.Popen(
        [sys.executable, "-m", "musicctl", "-c", str(sandbox / "config.toml"), "serve", "--port", "0"],
        env={**os.environ, "PATH": "/usr/bin:/bin"},
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        wait_for(state.is_file, alive=lambda: proc.poll() is None)
        writer = os.open(song, os.O_WRONLY)
        song.unlink()
        os.close(writer)
    finally:
        proc.send_signal(signal.SIGTERM)
    proc.communicate(timeout=20)
    assert proc.returncode == 0


def test_server_without_a_config_file_uses_defaults() -> None:
    answer = Service().command(["config", "show"])
    assert answer["ok"] and answer["data"] == {}


def test_a_client_can_find_the_server_of_a_config(sandbox: Path) -> None:
    answer = Service(sandbox / "config.toml").command(["config", "path"])["data"]
    assert answer["path"] == str(sandbox / "config.toml")
    assert answer["state_dir"] == str(load_config(sandbox / "config.toml").state_dir)


@contextmanager
def started(sandbox: Path) -> Iterator[subprocess.Popen[bytes]]:
    """`musicctl serve --with-stdin` once it can be reached; its input is a pipe from here."""
    line = [sys.executable, "-m", "musicctl", "-c", str(sandbox / "config.toml"), "serve", "--port", "0"]
    with subprocess.Popen([*line, "--with-stdin"], stdin=subprocess.PIPE) as proc:
        try:
            wait_for((sandbox / "state" / "serve.json").is_file, alive=lambda: proc.poll() is None)
            yield proc
        finally:
            proc.kill()


def test_the_server_ends_with_the_program_that_started_it(sandbox: Path) -> None:
    with started(sandbox) as proc:
        assert proc.stdin and proc.poll() is None
        proc.stdin.close()
        assert proc.wait(timeout=20) == 0
    assert not (sandbox / "state" / "serve.json").exists()


def test_the_server_ends_when_its_starter_is_killed(sandbox: Path) -> None:
    """Nobody closes the pipe then but the system."""
    state = sandbox / "state" / "serve.json"
    line = [sys.executable, "-m", "musicctl", "-c", str(sandbox / "config.toml"), "serve", "--port", "0"]
    script = "import subprocess, sys; subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE).wait()"
    starter = subprocess.Popen([sys.executable, "-c", script, *line, "--with-stdin"])
    wait_for(state.is_file, alive=lambda: starter.poll() is None)
    starter.kill()
    starter.wait()
    wait_for(lambda: not state.exists())


def test_a_change_that_runs_is_finished_before_the_server_ends(sandbox: Path) -> None:
    """A change holds the lock."""
    with started(sandbox) as proc, library_lock(sandbox / "state"):
        assert proc.stdin
        proc.stdin.close()
        with pytest.raises(subprocess.TimeoutExpired):
            proc.wait(timeout=1.5)
        assert not (sandbox / "state" / "serve.json").exists(), "nobody may begin another one"
    with started(sandbox) as proc:
        assert proc.poll() is None

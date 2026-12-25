"""`musicctl serve`: jobs with progress and cancel, the event stream, and shutdown."""

from __future__ import annotations

import http.client
import json
import logging
import os
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from musicctl import events, server
from musicctl.app import open_app
from musicctl.cli import main
from musicctl.commands import COMMANDS, CommandSpec, Context
from musicctl.core import jobs
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.jobs import Job, JobCancelled, JobThreads, Popen
from musicctl.core.lock import library_lock
from musicctl.download.resolver import resolve_and_download
from musicctl.download.spotdl import download_via_spotdl
from musicctl.events import EventHub
from musicctl.server import RpcServer, Service
from musicctl.services.control import Status
from musicctl.smart.tags import TagCache, Tags
from musicctl.sources.spotify import auth as spotify
from tests.conftest import executable
from tests.test_serve import call

log = logging.getLogger("musicctl")


@pytest.fixture
def rpc(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> Iterator[RpcServer]:
    """A running server that logs from INFO up and looks for changes every 50 ms."""
    caplog.set_level(logging.INFO, "musicctl")
    monkeypatch.setattr(server.transport, "HEARTBEAT_SECONDS", 1)
    monkeypatch.setattr(events, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(events, "EVENT_SOURCES", [events.library_changes])
    found = RpcServer(Service(sandbox / "config.toml"))
    threading.Thread(target=found.serve_forever, daemon=True).start()
    yield found
    found.service.close()
    found.shutdown()
    found.server_close()


@pytest.fixture
def command() -> Iterator[Callable[..., None]]:
    """Registers test commands; must be used before `rpc`, which builds the parser."""
    before = dict(COMMANDS.items())
    yield lambda name, run, mutates=False: COMMANDS.register(
        name, CommandSpec(name, "test", lambda p: None, run, mutates=mutates)
    )
    COMMANDS.restore(before)


class Listener:
    """A client of `GET /events`."""

    def __init__(self, rpc: RpcServer) -> None:
        self.connection = http.client.HTTPConnection("127.0.0.1", rpc.server_port, timeout=20)
        self.connection.request("GET", "/events", headers={"Authorization": f"Bearer {rpc.token}"})
        self.response = self.connection.getresponse()
        assert self.response.status == 200
        assert self.response.headers["Content-Type"] == "text/event-stream"

    def until(self, wanted: Callable[[dict[str, Any]], bool]) -> list[dict[str, Any]]:
        """Events up to the first wanted one."""
        seen = []
        deadline = time.monotonic() + 20
        while (line := self.response.readline()) and time.monotonic() < deadline:
            if line.startswith(b"data: "):
                seen.append(json.loads(line[6:]))
                if wanted(seen[-1]):
                    return seen
        raise AssertionError(f"nothing after {seen}")

    def finished(self, job: int) -> list[dict[str, Any]]:
        return self.until(lambda e: e["type"] == "finished" and e["job"] == job)


def wait_for(condition: Callable[[], object]) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def group_exists(pid: int) -> bool:
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_events_of_jobs_do_not_mix_even_from_their_threads(
    command: Callable[..., None], request: pytest.FixtureRequest
) -> None:
    """The warnings of worker threads count too."""
    both = threading.Barrier(2, timeout=10)

    def run(ctx: Context) -> int:
        name = ctx.args.command
        bar = ctx.steps()
        both.wait()
        with JobThreads(2) as pool:
            list(pool.map(lambda i: log.warning("%s thread %d", name, i), range(3)))
            pool.submit(log.warning, "%s pool", name).result()
        bar(1, 2, name)
        both.wait()
        ctx.progress().update(40.4, name)
        ctx.out.emit({"name": name}, "")
        return 0

    command("one", run)
    command("two", run)
    rpc = request.getfixturevalue("rpc")
    clients = [Listener(rpc), Listener(rpc)]
    ids = {name: call(rpc, "start", args=[name])["job"] for name in ("one", "two")}
    left = set(ids.values())

    def last(event: dict[str, Any]) -> bool:
        if event["type"] == "finished":
            left.discard(event["job"])
        return not left

    seen = clients[0].until(last)
    for name, ident in ids.items():
        own = [e for e in seen if e["job"] == ident]
        assert all(name in json.dumps(e) for e in own)
        assert sum(e["type"] == "log" and e["level"] == "warning" for e in own) == 4
        assert [(e["done"], e["total"], e["message"]) for e in own if e["type"] == "progress"] == [
            (1, 2, name),
            (40, 100, name),
        ]
        assert own[-1]["envelope"]["data"] == {"name": name}
        assert len(own[-1]["envelope"]["meta"]["warnings"]) == 4
    left = set(ids.values())
    assert clients[1].until(last) == seen


def test_cancel_passes_broad_handlers_and_is_a_distinct_error(
    command: Callable[..., None], request: pytest.FixtureRequest
) -> None:
    started = threading.Event()

    def stubborn(ctx: Context) -> int:
        bar = ctx.steps()
        while True:
            try:
                started.set()
                bar(1, 2, "working")
                time.sleep(0.01)
            except Exception:  # noqa: BLE001
                pass

    command("stubborn", stubborn, mutates=True)
    rpc: RpcServer = request.getfixturevalue("rpc")
    client = Listener(rpc)
    job = call(rpc, "start", args=["stubborn"])["job"]
    assert started.wait(10)
    [running] = call(rpc, "jobs")
    assert running["running"] and running["envelope"] is None
    assert call(rpc, "cancel", job=job) == {"job": job, "running": True}
    envelope = client.finished(job)[-1]["envelope"]
    assert not envelope["ok"]
    assert envelope["error"] == {
        "type": "JobCancelled",
        "message": "Cancelled.",
        "exit_code": 130,
        "action": "",
    }
    [done] = call(rpc, "jobs")
    assert done["envelope"] == envelope and done["progress"]["message"] == "working"
    assert call(rpc, "cancel", job=job) == {"job": job, "running": False}
    for wrong in (99, True, "1"):
        assert call(rpc, "cancel", job=wrong)["code"] == -32602
    with library_lock(rpc.service.app().cfg.state_dir, timeout=0):
        pass


def test_jobs_wait_for_each_other_but_not_for_other_programs(
    command: Callable[..., None], request: pytest.FixtureRequest
) -> None:
    """A lock file that is opened elsewhere stands for another process."""
    go = threading.Event()
    order: list[str] = []

    def slow(ctx: Context) -> int:
        order.append("slow")
        go.wait(10)
        return 0

    command("slow", slow, mutates=True)
    command("quick", lambda ctx: order.append("quick") or 0, mutates=True)
    rpc: RpcServer = request.getfixturevalue("rpc")
    client = Listener(rpc)
    first = call(rpc, "start", args=["slow"])["job"]
    wait_for(lambda: order)
    second = call(rpc, "start", args=["--lock-timeout", "0", "quick"])["job"]
    third = call(rpc, "start", args=["--lock-timeout", "0", "quick"])["job"]
    client.until(lambda e: e["type"] == "log" and "Waiting for another job" in e["message"])
    assert call(rpc, "command", args=["--lock-timeout", "0", "quick"])["error"]["exit_code"] == 3
    assert call(rpc, "cancel", job=third)["running"]
    assert client.finished(third)[-1]["envelope"]["error"]["type"] == "JobCancelled"
    go.set()
    assert client.finished(second)[-1]["envelope"]["ok"]
    assert order == ["slow", "quick"] and first < second
    from musicctl.platform.locks import take

    with (rpc.service.app().cfg.state_dir / "sync.lock").open("a") as other:
        take(other)
        job = call(rpc, "start", args=["--lock-timeout", "0", "quick"])["job"]
        assert client.finished(job)[-1]["envelope"]["error"]["exit_code"] == 3


@pytest.fixture
def waiting(rpc: RpcServer) -> Iterator[tuple[Path, Callable[[], None], list[dict[str, Any]]]]:
    """A shuffle that waits for another program: the playlist, what ends the wait, and where the answer will be."""
    from musicctl.platform.locks import release, take

    songs = [f"{name} - Song.mp3" for name in "ABCDEFGHIJ"]
    playlist = rpc.service.app().cfg.playlists_dir / "Long.m3u"
    playlist.write_text("".join(f"../Tracks/{song}\n" for song in songs))
    answers: list[dict[str, Any]] = []
    lock = rpc.service.app().cfg.state_dir / "sync.lock"
    lock.parent.mkdir(exist_ok=True)
    with lock.open("a") as other:
        take(other)
        args = {"args": ["shuffle", "--", "Long"], "request": "gui-1"}
        asked = threading.Thread(target=lambda: answers.append(call(rpc, "command", **args)))
        asked.start()
        wait_for(lambda: "gui-1" in rpc.service._requests._running)

        def go_on() -> None:
            if not other.closed:
                release(other)
            asked.join(10)

        yield playlist, go_on, answers
        go_on()


def test_a_change_that_waits_is_cancelled_and_the_playlist_is_as_before(
    rpc: RpcServer, waiting: tuple[Path, Callable[[], None], list[dict[str, Any]]]
) -> None:
    playlist, go_on, answers = waiting
    before = playlist.read_text()
    assert call(rpc, "cancel_request", request="gui-1") == {"request": "gui-1", "cancelled": True}
    wait_for(lambda: answers)
    assert answers[0]["error"]["type"] == "JobCancelled"
    go_on()
    assert playlist.read_text() == before
    assert call(rpc, "cancel_request", request="gui-1") == {"request": "gui-1", "cancelled": False}


def test_a_change_that_has_begun_is_finished(
    command: Callable[..., None], request: pytest.FixtureRequest
) -> None:
    begun, go = threading.Event(), threading.Event()
    done: list[int] = []

    def two_steps(ctx: Context) -> int:
        bar = ctx.steps()
        for step in (1, 2):
            bar(step, 2, "changing")
            done.append(step)
            begun.set()
            go.wait(10)
        return 0

    command("two-steps", two_steps, mutates=True)
    rpc: RpcServer = request.getfixturevalue("rpc")
    answers: list[dict[str, Any]] = []
    args = {"args": ["two-steps"], "request": "gui-2"}
    asked = threading.Thread(target=lambda: answers.append(call(rpc, "command", **args)))
    asked.start()
    assert begun.wait(10)
    assert call(rpc, "command", args=["list"], request="gui-2")["code"] == -32602, "the name is taken"
    assert not call(rpc, "cancel_request", request="gui-2")["cancelled"]
    go.set()
    asked.join(10)
    assert answers[0]["ok"] and done == [1, 2]


SLOW_LOGIN = """
import json, pathlib, sys, time
folder = pathlib.Path(__file__).parent
json.load(sys.stdin)
(folder / "token").write_text("saved")
while not (folder / "go").exists():
    time.sleep(0.01)
print(json.dumps(True))
"""
"""The program that saves a login of Spotify, and then takes a while to end."""


def test_a_login_is_never_called_cancelled_once_it_is_saved(
    rpc: RpcServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It takes no lock, so nobody can tell whether it has written something."""
    helpers = tmp_path / "helpers"
    helpers.mkdir()
    (helpers / "spotify_auth.py").write_text(SLOW_LOGIN)
    monkeypatch.setattr(spotify, "HELPERS_DIR", helpers)
    monkeypatch.setattr(spotify, "spotdl_python", lambda: sys.executable)
    answers: list[dict[str, Any]] = []
    args = {"args": ["auth", "spotify", "--finish=http://127.0.0.1:9900/?code=x"], "request": "gui-3"}
    asked = threading.Thread(target=lambda: answers.append(call(rpc, "command", **args)))
    asked.start()
    wait_for((helpers / "token").exists)
    call(rpc, "cancel_request", request="gui-3")
    (helpers / "go").touch()
    asked.join(10)
    assert answers[0]["ok"], answers[0]["error"]


def test_only_the_last_finished_jobs_are_kept(rpc: RpcServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server.service, "JOBS_KEPT", 2)
    for _ in range(5):
        job = call(rpc, "start", args=["list"])["job"]
        wait_for(lambda: call(rpc, "jobs")[-1]["envelope"])
    assert [j["job"] for j in call(rpc, "jobs")] == [job - 2, job - 1, job]


def test_refused_and_wrong_commands_finish_like_others(rpc: RpcServer) -> None:
    client = Listener(rpc)
    for args in (["browse"], ["nope"], [], ["--help"]):
        job = call(rpc, "start", args=args)["job"]
        assert client.finished(job)[-1]["envelope"]["error"]["exit_code"] == 2


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"Authorization": "Bearer wrong"}, 401),
        ({}, 401),
        ({"Origin": "https://evil.example"}, 403),
        ({"Host": "evil.example:8765"}, 403),
    ],
)
def test_event_stream_is_protected_like_requests(
    rpc: RpcServer, headers: dict[str, str], status: int
) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", rpc.server_port, timeout=20)
    token = {"Authorization": f"Bearer {rpc.token}"} if headers and "Authorization" not in headers else {}
    connection.request("GET", "/events", headers=token | headers)
    response = connection.getresponse()
    assert response.status == status
    assert not [h for h in response.headers if h.lower().startswith("access-control")]
    connection.close()


def test_library_events_name_changed_playlists_once(rpc: RpcServer, sandbox: Path) -> None:
    client = Listener(rpc)
    track = str(sandbox / "Tracks" / "Alpha - One.mp3")
    assert main(["-c", str(sandbox / "config.toml"), "-q", "add", track, "-p", "Mix"]) == 0
    assert client.until(lambda e: True) == [{"type": "library", "playlists": ["Mix"]}]
    (sandbox / "Tracks" / ".hidden.tmp").write_text("unfinished")
    time.sleep(0.3)
    (sandbox / "Tracks" / "New - Song.mp3").write_bytes(b"ID3")
    assert client.until(lambda e: True) == [{"type": "library", "playlists": None}]


def test_library_events_tell_of_likes_from_a_terminal(rpc: RpcServer, sandbox: Path) -> None:
    client = Listener(rpc)
    for command in ("like", "unlike"):
        assert main(["-c", str(sandbox / "config.toml"), "-q", command, "Alpha - One.mp3"]) == 0
        assert client.until(lambda e: True) == [{"type": "library", "playlists": ["Liked"]}], command


def test_library_events_tell_of_pins_and_rules_from_a_terminal(rpc: RpcServer, sandbox: Path) -> None:
    def run(*argv: str) -> None:
        assert main(["-c", str(sandbox / "config.toml"), "-q", *argv]) == 0

    run("playlist", "create", "Gym")
    client = Listener(rpc)
    for argv in (
        ["playlist", "pin", "Gym"],
        ["playlist", "unpin", "Gym"],
        ["smart", "save", "Gym", "--overwrite", "--rule", '{"where": "genre:rap"}'],
        ["smart", "delete", "Gym"],
    ):
        run(*argv)
        assert client.until(lambda e: True) == [{"type": "library", "playlists": None}], argv
    run("playlist", "pin", "Gym")
    client.until(lambda e: True)
    run("playlist", "rename", "Gym", "Run")
    client.until(lambda e: e["playlists"] is None or "Run" in e["playlists"])
    time.sleep(0.3)
    run("playlist", "delete", "Run")
    client.until(lambda e: e["playlists"] is None or "Run" in e["playlists"])


def test_player_events_carry_the_status(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "follow", lambda cfg, stop: iter([Status("mpv", "playing", title="One")]))
    hub = EventHub(lambda: cfg)
    event = hub.subscribe().get(timeout=10)
    hub.close()
    assert event == {"type": "player", **asdict(Status("mpv", "playing", title="One"))}


def test_polling_only_while_somebody_listens(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "EVENT_SOURCES", [events.library_changes])
    monkeypatch.setattr(events, "POLL_SECONDS", 0.01)
    looked: list[int] = []
    monkeypatch.setattr(events, "stamp", lambda *dirs: looked.append(1) or frozenset())
    hub = EventHub(lambda: cfg)
    time.sleep(0.05)
    assert not looked
    one, two = hub.subscribe(), hub.subscribe()
    hub.unsubscribe(one)
    count = len(looked)
    wait_for(lambda: len(looked) > count + 2)
    hub.unsubscribe(two)
    time.sleep(0.05)
    count = len(looked)
    time.sleep(0.05)
    assert len(looked) == count


def test_slow_client_is_told_and_does_not_block_others(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events, "QUEUE_SIZE", 3)
    monkeypatch.setattr(events, "EVENT_SOURCES", [])
    hub = EventHub(lambda: cfg)
    slow, fast = hub.subscribe(), hub.subscribe()
    for i in range(5):
        hub.publish({"n": i})
        assert fast.get_nowait() == {"n": i}
    assert [slow.get_nowait() for _ in range(slow.qsize())] == [{"type": "missed"}, {"n": 3}, {"n": 4}]
    hub.unsubscribe(slow)
    hub.unsubscribe(fast)


def test_dead_client_is_noticed(rpc: RpcServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server.transport, "HEARTBEAT_SECONDS", 0.02)
    with socket.create_connection(("127.0.0.1", rpc.server_port)) as raw:
        raw.sendall(
            f"GET /events HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {rpc.token}\r\n\r\n".encode()
        )
        received = b""
        while b":\n\n" not in received:
            received += raw.recv(1000)
        assert len(rpc.service.hub._clients) == 1
    wait_for(lambda: not rpc.service.hub._clients)


def test_close_cancels_jobs_and_ends_streams(
    command: Callable[..., None], request: pytest.FixtureRequest
) -> None:
    def endless(ctx: Context) -> int:
        while True:
            ctx.steps()(1, 2, "x")
            time.sleep(0.01)

    command("endless", endless)
    rpc: RpcServer = request.getfixturevalue("rpc")
    client = Listener(rpc)
    job = call(rpc, "start", args=["endless"])["job"]
    client.until(lambda e: e["type"] == "progress")
    rpc.service.close()
    assert client.finished(job)[-1]["envelope"]["error"]["type"] == "JobCancelled"
    assert client.response.read() == b"" or client.response.isclosed()
    assert "stopping" in call(rpc, "start", args=["list"])["message"]


FAKE_SPOTDL = """#!{python}
import os, subprocess, sys, time
folder = os.getcwd()
code = "import sys, time; f = open(sys.argv[1], 'w'); f.write('x'); f.flush(); time.sleep(60)"
subprocess.Popen([sys.executable, "-c", code, folder + "/Slow - Song.mp3"])
time.sleep(60)
"""
"""A spotDL that writes half a file through a program of its own and never ends."""


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="needs /proc")
def test_cancelled_download_ends_its_programs_and_leaves_no_partial_file(
    cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What is in the library is somebody else's."""
    (tmp_path / "bin").mkdir()
    spotdl = tmp_path / "bin" / "spotdl"
    spotdl.write_text(FAKE_SPOTDL.format(python=sys.executable))
    executable(spotdl)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    (cfg.tracks_dir / "Slow - Song.lrc").write_text("mine", encoding="utf-8")
    before = sorted(cfg.tracks_dir.rglob("*"))
    job, other = Job(), Job()
    outcome: list[BaseException] = []

    def work() -> None:
        """It must not go on with yt-dlp."""
        with job.active():
            try:
                resolve_and_download(cfg, query="Slow - Song")
            except BaseException as exc:  # noqa: BLE001
                outcome.append(exc)

    with other.active():
        survivor = Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    thread = threading.Thread(target=work)
    thread.start()
    wait_for(lambda: list(cfg.tracks_dir.rglob("*/Slow - Song.mp3")))
    [child] = job._children
    job.cancel()
    thread.join(10)
    assert [type(e) for e in outcome] == [JobCancelled]
    assert sorted(cfg.tracks_dir.rglob("*")) == before
    wait_for(lambda: not group_exists(child.pid))
    assert survivor.poll() is None
    other.cancel()
    with pytest.raises(JobCancelled):
        survivor.wait(10)
    with other.active(), pytest.raises(JobCancelled):
        download_via_spotdl("Slow - Song", cfg)


FAKE_YTDLP = """#!{python}
import json, sys, time
if "--dump-json" in sys.argv:
    print(json.dumps(dict(id="slowsong001", title="Slow - Song", channel="Slow", duration=60)))
    sys.exit()
folder = next(a for a in sys.argv if a.startswith("temp:")).removeprefix("temp:")
open(folder + "/Slow - Song.webm.part", "w").close()
time.sleep(60)
"""


def test_cancelled_ytdlp_download_leaves_nothing(
    cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ytdlp = tmp_path / "yt-dlp"
    ytdlp.write_text(FAKE_YTDLP.format(python=sys.executable))
    executable(ytdlp)
    monkeypatch.setenv("PATH", str(tmp_path))
    before = sorted(cfg.tracks_dir.rglob("*"))
    job = Job()

    def cancel() -> None:
        wait_for(lambda: list(cfg.tracks_dir.rglob("*.part")))
        job.cancel()

    threading.Thread(target=cancel).start()
    with job.active(), pytest.raises(JobCancelled):
        resolve_and_download(cfg, query="Slow - Song", searches=("youtube",))
    assert sorted(cfg.tracks_dir.rglob("*")) == before


def test_without_a_job_processes_behave_as_usual() -> None:
    script = "import os, sys; print(sys.stdin.read(), getattr(os, 'getpgrp', int)()); sys.exit(3)"
    done = jobs.run([sys.executable, "-c", script], input="é", capture_output=True)
    assert (done.returncode, done.stdout.split()) == (3, ["é", str(getattr(os, "getpgrp", int)())])


def test_store_writes_survive_a_cancelled_job(cfg: MusicConfig) -> None:
    """Saving a playlist has no point where it can be cancelled."""
    store = open_app(load_config(cfg.path)).store
    job = Job()
    job.cancel()
    with job.active():
        store.save("Mix", [])
    assert store.exists("Mix")


@pytest.mark.parametrize("args", [["search", "alpha"], ["home"], ["artists"], ["albums"], ["stats", "all"]])
def test_clients_hear_how_far_the_first_reading_of_the_library_is(
    cfg: MusicConfig, rpc: RpcServer, args: list[str]
) -> None:
    for i in range(40):
        (cfg.tracks_dir / f"Many {i} - Song.mp3").write_bytes(b"x")
    listener = Listener(rpc)
    assert call(rpc, "command", args=args)["ok"]
    heard = listener.until(lambda event: event["type"] == "reading" and event["done"] == 40)
    assert {"type": "reading", "done": 20, "total": 44} in heard


def test_the_library_is_read_while_the_server_answers_and_a_stop_keeps_what_was_read(
    cfg: MusicConfig, rpc: RpcServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    for i in range(400):
        (cfg.tracks_dir / f"Many {i} - Song.mp3").write_bytes(b"x")

    def slow(path: Path) -> Tags:
        time.sleep(0.01)
        return Tags(title=path.stem, mtime=path.stat().st_mtime)

    monkeypatch.setattr("musicctl.smart.tags.read_tags", slow)
    listener = Listener(rpc)
    rpc.service.load()
    listener.until(lambda event: event["type"] == "reading" and event["done"] == 40)
    assert call(rpc, "command", args=["config", "show"])["ok"], "what does not need the songs does not wait"
    rpc.service.close()
    kept = len(TagCache(cfg.state_dir).entries)
    assert 40 <= kept < 400

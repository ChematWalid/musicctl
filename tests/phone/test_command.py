"""`musicctl phone`, and the server as long as it runs."""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest

from musicctl.cli import main
from musicctl.core import secrets
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig, load_config
from musicctl.errors import MusicctlError, NoTimersError, UsageError
from musicctl.phone import running, transport
from musicctl.platform import timers as system_timers
from musicctl.server.service import Service
from musicctl.services import phone, timers
from tests.conftest import on_linux
from tests.phone.asking import proof

type Run = Callable[..., tuple[int, Any]]


@pytest.fixture
def here(cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MusicConfig:
    """The library, a free port and secrets of nobody."""
    monkeypatch.setattr(secrets, "SECRETS_PATH", tmp_path / "secrets.toml")
    monkeypatch.setattr(running, "LOOK_SECONDS", 0.05)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    assert cfg.path is not None
    cfg.path.write_text(
        cfg.path.read_text(encoding="utf-8") + f"\n[phone]\nport = {port}\n", encoding="utf-8"
    )
    return load_config(cfg.path)


@pytest.fixture
def run(here: MusicConfig, capsys: pytest.CaptureFixture[str]) -> Run:
    def run(*words: str) -> tuple[int, Any]:
        capsys.readouterr()
        code = main(["-c", str(here.path), "--json", "phone", *words])
        return code, json.loads(capsys.readouterr().out)

    return run


@pytest.fixture
def system(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What the system was told to do with the server; it has it running then."""
    told: list[str] = []

    def state(cfg: MusicConfig, name: str) -> timers.TimerStatus:
        return timers.TimerStatus(name, enabled=told[-1:] == ["on"], ok=True, running=told[-1:] == ["on"])

    monkeypatch.setattr(timers, "enable", lambda cfg, name: told.append("on"))
    monkeypatch.setattr(timers, "disable", lambda cfg, name: told.append("off"))
    monkeypatch.setattr(timers, "status", state)
    return told


def set_phone(cfg: MusicConfig, line: str) -> None:
    assert cfg.path is not None
    cfg.path.write_text(f"{cfg.path.read_text(encoding='utf-8')}{line}\n", encoding="utf-8")


def pinged(cfg: MusicConfig, password: str, user: str = "musicctl") -> str:
    """`ok`, or the message of the refusal."""
    connection = http.client.HTTPConnection("127.0.0.1", phone.settings(cfg).port, timeout=5)
    try:
        connection.request(
            "GET", "/rest/ping?" + urlencode(proof(user, password) | {"f": "json", "c": "Tempus"})
        )
        answer = json.loads(connection.getresponse().read())["subsonic-response"]
    finally:
        connection.close()
    return "ok" if answer["status"] == "ok" else str(answer["error"]["message"])


@contextmanager
def serving(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """The server in a thread, where no signals can be set; gives how often it began."""
    begun: list[int] = []
    stops: list[Callable[[], object]] = []

    @contextmanager
    def on_stop(stop: Callable[[], object]) -> Iterator[None]:
        stops.append(stop)
        yield

    monkeypatch.setattr(running, "on_stop", on_stop)
    thread = threading.Thread(target=running.serve, args=(cfg,), kwargs={"ready": lambda: begun.append(1)})
    thread.start()
    try:
        until(lambda: begun)
        yield begun
    finally:
        stops[0]()
        thread.join(timeout=10)
        assert not thread.is_alive()


def until(there: Callable[[], object]) -> None:
    deadline = time.monotonic() + 10
    while not there():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_it_is_off_until_somebody_turns_it_on(run: Run, here: MusicConfig, system: list[str]) -> None:
    code, said = run("status")
    port = phone.settings(here).port
    assert code == 0
    assert said["data"] == {
        "on": False,
        "running": False,
        "possible": True,
        "why": "",
        "ok": None,
        "reach": "tailscale",
        "addresses": [f"http://127.0.0.1:{port}"],
        "user": "musicctl",
        "has_password": False,
        "last_seen": None,
        "apps": [
            {"name": app.name, "system": app.system, "page": app.page, "tried": app.tried, "hint": app.hint}
            for app in phone.APPS
        ],
    }
    assert [(app.name, app.tried) for app in phone.APPS] == [
        ("Tempus", "emulator"),
        ("Amperfy", "requests"),
        ("Subtracks", "requests"),
    ]


def test_on_makes_a_password_and_never_says_it(run: Run, here: MusicConfig, system: list[str]) -> None:
    code, said = run("on")
    made = secrets.saved_secret(phone.PASSWORD)
    assert (code, system, said["data"]["on"], said["data"]["has_password"]) == (0, ["on"], True, True)
    assert made and made not in json.dumps(said)
    run("on")
    assert secrets.saved_secret(phone.PASSWORD) == made, "the phone need not log in again"
    assert run("off")[1]["data"]["on"] is False
    assert system == ["on", "on", "off"]


def test_a_new_password_is_shown_once_and_kept_nowhere_else(
    run: Run, here: MusicConfig, system: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    first, second = (run("password")[1]["data"] for _ in range(2))
    assert first["user"] == "musicctl" and first["password"] != second["password"]
    assert re.fullmatch(r"([a-z2-9]{5}-){4}[a-z2-9]{5}", second["password"])
    assert len(set(phone.LETTERS)) ** (phone.GROUPS * phone.GROUP) >= 2**100
    run("on")
    assert run("status")[1]["data"]["has_password"] is True
    files = [p for p in here.state_dir.rglob("*") if p.is_file()]
    assert not [p for p in files if second["password"].encode() in p.read_bytes()]
    assert second["password"] not in caplog.text
    assert [entry.title for entry in ActivityLog(here.state_dir).entries()] == [
        "Turned on the music for the phone"
    ]
    if os.name == "posix":
        assert Path(secrets.SECRETS_PATH).stat().st_mode & 0o077 == 0


def test_a_dry_run_changes_nothing(run: Run, here: MusicConfig, system: list[str]) -> None:
    for action in ("on", "off", "password", "serve"):
        main(["-c", str(here.path), "-n", "phone", action])
    assert system == [] and secrets.saved_secret(phone.PASSWORD) is None


def test_the_password_goes_to_the_one_client_that_asks(
    here: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`serve` tells all clients what a command said, so it refuses the command and has a method of its own."""
    service = Service(here.path)
    events: list[dict[str, Any]] = []
    monkeypatch.setattr(service.hub, "publish", events.append)
    made = service.phone_password()
    assert made["password"] == secrets.saved_secret(phone.PASSWORD)
    for action in ("password", "serve"):
        assert service.command(["phone", action])["ok"] is False
    assert secrets.saved_secret(phone.PASSWORD) == made["password"]
    assert made["password"] not in json.dumps([events, service.list_jobs()])
    with pytest.raises(UsageError):
        Service(here.path, dry_run=True).phone_password()


def test_without_timers_it_says_why(run: Run, here: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    """`why` is for the GUI, so it names no command."""

    def refuse(*_: object) -> None:
        raise NoTimersError("This needs systemd, which does not run here.")

    monkeypatch.setattr(system_timers, "enable", refuse)
    monkeypatch.setattr(system_timers, "state", refuse)
    code, said = run("status")
    assert (code, said["data"]["possible"]) == (0, False)
    assert said["data"]["why"] == "This needs systemd, which does not run here."
    code, said = run("on")
    assert (code != 0, said["ok"], said["data"]["possible"]) == (True, False, False)
    assert "`musicctl phone serve`" in said["error"]["message"]


@pytest.mark.parametrize("line", ['reach = "everywhere"', "port = 80", 'port = "x"', 'user = ""', "user = 5"])
def test_settings_that_cannot_be_are_refused(cfg: MusicConfig, line: str) -> None:
    set_phone(cfg, f"[phone]\n{line}")
    with pytest.raises(UsageError):
        phone.settings(load_config(cfg.path))


def test_it_answers_and_notes_who_was_here(
    here: MusicConfig, system: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    password = phone.password(here)
    with serving(here, monkeypatch):
        assert pinged(here, "wrong") == "Wrong username or password."
        assert phone.status(here)["last_seen"] is None, "only a login that worked"
        assert pinged(here, password) == "ok"
        assert phone.status(here)["last_seen"]["app"] == "Tempus"
        assert timers.runs(here, "phone")
        with pytest.raises(MusicctlError):
            running.serve(here)
    assert not timers.runs(here, "phone")


def test_a_new_password_counts_at_once(here: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    old = phone.password(here)
    with serving(here, monkeypatch) as begun:
        assert pinged(here, old) == "ok"
        new = phone.new_password(here)["password"]
        until(lambda: len(begun) == 2)
        assert pinged(here, new) == "ok"
        assert pinged(here, old) == "Wrong username or password."


def test_a_new_password_counts_for_a_phone_that_is_connected_too(
    here: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It may be the lost one."""
    asked = "/rest/ping?" + urlencode(proof("musicctl", phone.password(here)) | {"f": "json"})
    with serving(here, monkeypatch) as begun:
        connection = http.client.HTTPConnection("127.0.0.1", phone.settings(here).port, timeout=5)
        connection.request("GET", asked)
        assert b'"ok"' in connection.getresponse().read()
        phone.new_password(here)
        until(lambda: len(begun) == 2)
        with pytest.raises(ConnectionError):
            connection.request("GET", asked)
            connection.getresponse()
        connection.close()


def test_a_config_that_breaks_leaves_the_old_one_in_use(
    here: MusicConfig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    password = phone.password(here)
    assert here.path is not None
    good = here.path.read_text(encoding="utf-8")
    with serving(here, monkeypatch) as begun:
        here.path.write_text("[phone", encoding="utf-8")
        until(lambda: "the old settings stay in use" in caplog.text)
        assert pinged(here, password) == "ok"
        here.path.write_text(f'{good}user = "me"\n', encoding="utf-8")
        until(lambda: len(begun) == 2)
        assert pinged(here, password, user="me") == "ok"


def test_a_port_that_is_taken_is_said(here: MusicConfig) -> None:
    with socket.socket() as other:
        other.bind(("127.0.0.1", phone.settings(here).port))
        other.listen()
        with pytest.raises(MusicctlError, match="Another one can be set"), running._server(here):
            pass


def test_what_an_app_calls_itself_is_cut(here: MusicConfig, system: list[str]) -> None:
    running.Seen(here)("Evil\n\x1b[31m" + "x" * 500)
    assert phone.status(here)["last_seen"]["app"] == "Evil[31m" + "x" * 30


@pytest.mark.parametrize(
    ("address", "near"),
    [
        ("127.0.0.1", True),
        ("192.168.1.7", True),
        ("10.0.0.9", True),
        ("100.101.102.103", True),
        ("8.8.8.8", False),
        ("100.128.0.1", False),
    ],
)
def test_nobody_from_the_internet_is_answered(address: str, near: bool) -> None:
    """Whatever a router lets through."""
    assert transport.is_near(address) is near


class WayOut:
    """A socket whose way out starts at `address`; none if that is empty."""

    def __init__(self, address: str) -> None:
        self.address = address

    def __enter__(self) -> WayOut:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def connect(self, _: object) -> None:
        if not self.address:
            raise OSError("Network is unreachable")

    def getsockname(self) -> tuple[str, int]:
        return self.address, 0


@pytest.mark.parametrize(
    ("way_out", "shown"),
    [
        ("192.168.1.7", ["192.168.1.7"]),
        ("", ["172.17.0.1", "192.168.1.7"]),
        ("8.8.8.8", ["172.17.0.1", "192.168.1.7"]),
    ],
)
def test_at_home_only_the_address_of_the_way_out_is_shown(
    monkeypatch: pytest.MonkeyPatch, way_out: str, shown: list[str]
) -> None:
    own = ("127.0.1.1", "172.17.0.1", "192.168.1.7", "8.8.8.8")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_: [(0, 0, 0, "", (address, 0)) for address in own])
    monkeypatch.setattr(socket, "socket", lambda *_: WayOut(way_out))
    chosen = phone.PhoneSettings(reach="home")
    assert chosen.host == "0.0.0.0" and phone.DEFAULTS.host == "127.0.0.1"
    assert phone.addresses(chosen) == [f"http://{address}:8766" for address in shown]


@on_linux("a process of Windows cannot be asked to end this way")
def test_the_command_answers_until_it_is_stopped(here: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    """As the system runs it: a process of its own, in a home of nobody."""
    home = here.state_dir / "home"
    home.mkdir(parents=True)
    server = subprocess.Popen(
        [sys.executable, "-m", "musicctl", "-c", str(here.path), "phone", "serve", "--wait"],
        env={"HOME": str(home), "PATH": "/nonexistent", "PYTHONPATH": os.pathsep.join(sys.path)},
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        until(lambda: timers.runs(here, "phone") and _listens(here))
        monkeypatch.setattr(secrets, "SECRETS_PATH", home / ".config/musicctl/secrets.toml")
        made = secrets.saved_secret(phone.PASSWORD)
        assert made and pinged(here, made) == "ok"
    finally:
        server.terminate()
        _, said = server.communicate(timeout=15)
    assert server.returncode == 0
    assert made not in said


def _listens(cfg: MusicConfig) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", phone.settings(cfg).port)) == 0

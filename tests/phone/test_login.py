"""Who gets an answer, and in which form."""

from __future__ import annotations

import logging
import subprocess
import sys
from collections.abc import Callable

import pytest

from musicctl.core.config import MusicConfig
from musicctl.phone import Api, Login, asked, endpoints
from musicctl.phone.limits import TRIES, TRIES_SECONDS, Connections, Limit, Tries
from musicctl.phone.login import _same
from musicctl.phone.refusal import WRONG_LOGIN, Refusal
from tests.phone.asking import PASSWORD, USER, XML, api_of, ask, ask_xml, proof, target


@pytest.fixture
def api(cfg: MusicConfig) -> Api:
    return api_of(cfg)


def code(answer: dict[str, object]) -> object:
    assert answer["status"] == "failed"
    error = answer["error"]
    assert isinstance(error, dict)
    return error["code"]


@pytest.mark.parametrize("name", ["ping", "ping.view"])
def test_the_right_login_is_answered_in_both_forms(api: Api, name: str) -> None:
    assert ask(api, name)["status"] == "ok"
    root = ask_xml(api, name)
    assert (root.tag, root.get("status"), root.get("version")) == (f"{XML}subsonic-response", "ok", "1.16.1")
    assert root.get("openSubsonic") == "true"


@pytest.mark.parametrize(
    ("login", "expected"),
    [
        (proof(user="nobody"), 40),
        (proof(password="wrong"), 40),
        (proof(password=""), 40),
        (proof(user="nobody", password=""), 40),
        (proof(user=""), 10),
        (proof(salt=""), 10),
        ({}, 10),
        (proof() | {"t": ""}, 10),
        (proof() | {"t": "é" * 32}, 40),
        ({"u": USER, "p": PASSWORD}, 42),
        ({"apiKey": PASSWORD}, 42),
    ],
)
def test_every_other_login_is_refused(api: Api, login: dict[str, str], expected: int) -> None:
    assert code(ask(api, "ping", login)) == expected
    assert code(ask(api, "thereIsNoSuchThing", login)) == expected, "it does not say what there is"


@pytest.mark.parametrize(("user", "password"), [("", "x"), ("x", ""), ("", "")])
def test_there_is_no_server_without_a_login(user: str, password: str) -> None:
    with pytest.raises(ValueError):
        Login(user, password)


def test_user_and_password_are_both_compared_whatever_is_wrong(
    monkeypatch: pytest.MonkeyPatch, api: Api
) -> None:
    compared: list[str] = []

    def same(one: str, other: str) -> bool:
        compared.append(other)
        return _same(one, other)

    monkeypatch.setattr("musicctl.phone.login._same", same)
    ask(api, "ping", proof(user="nobody"))
    assert len(compared) == 2 and compared[0] == USER


def test_what_there_is_not_gets_the_answer_that_apps_do_not_show(api: Api) -> None:
    for name in ("getPodcasts", "../ping", "ping/..", ""):
        assert code(ask(api, name)) == 70
    assert b'code="70"' in api.answer(target("ping").replace("/rest/", "/"), "127.0.0.1").body


def test_the_extensions_are_told_without_a_login(api: Api) -> None:
    assert ask(api, "getOpenSubsonicExtensions", {})["openSubsonicExtensions"] == [
        {"name": "songLyrics", "versions": [1]}
    ]


def test_the_user_may_listen_and_nothing_else(api: Api) -> None:
    user = ask(api, "getUser", username="somebody")["user"]
    assert user["username"] == USER
    assert {name for name, may in user.items() if may is True} == {
        "scrobblingEnabled",
        "streamRole",
        "downloadRole",
    }


def wrong(tries: Tries, address: str) -> str:
    def login() -> None:
        raise Refusal(WRONG_LOGIN, "wrong")

    with pytest.raises(Refusal) as refusal:
        tries.check(address, login)
    return refusal.value.message


def right(tries: Tries, address: str) -> bool:
    try:
        tries.check(address, lambda: None)
    except Refusal:
        return False
    return True


@pytest.fixture
def clock() -> list[float]:
    return [1000.0]


def test_after_some_wrong_tries_an_address_has_to_wait(clock: list[float]) -> None:
    tries = Tries(clock=lambda: clock[0])
    for _ in range(TRIES.each):
        assert wrong(tries, "10.0.0.1") == "wrong"
    assert not right(tries, "10.0.0.1"), "even with the right password"
    assert right(tries, "10.0.0.2")
    clock[0] += TRIES_SECONDS
    assert right(tries, "10.0.0.1")


def test_many_addresses_together_have_to_wait_too(clock: list[float]) -> None:
    tries = Tries(Limit(each=5, all=10), lambda: clock[0])
    for number in range(10):
        wrong(tries, f"10.0.0.{number}")
    assert not right(tries, "10.0.1.1")


def test_the_limit_holds_for_an_api(api: Api) -> None:
    for _ in range(TRIES.each):
        ask(api, "ping", proof(password="wrong"))
    assert code(ask(api, "ping")) == WRONG_LOGIN


def test_what_is_no_guess_does_not_count(api: Api) -> None:
    for _ in range(TRIES.each + 1):
        ask(api, "ping", {})
    assert ask(api, "ping")["status"] == "ok"


def test_connections_are_counted_for_each_address_and_in_all() -> None:
    connections = Connections(Limit(each=2, all=3))
    assert [connections.take(address) for address in "aaabb"] == [True, True, False, True, False]
    connections.release("a")
    assert connections.take("b") and not connections.take("a")


def test_a_fault_says_nothing_of_the_request(
    api: Api, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(request: asked.Asked) -> dict[str, object]:
        raise OSError(request.params.get("s"))

    monkeypatch.setitem(endpoints.ENDPOINTS, "ping", asked.Endpoint(broken))
    with caplog.at_level(logging.DEBUG, "musicctl"):
        answer = ask(api, "ping", proof(salt="overheard"))
    assert code(answer) == 0
    assert "OSError" in caplog.text
    assert "overheard" not in caplog.text + str(answer)


def loads(module: str) -> Callable[[str], bool]:
    code = f"import sys, {module}; print(*sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8", check=True)
    return done.stdout.split().__contains__


def test_the_server_for_the_phone_loads_nothing_that_runs_a_command() -> None:
    loaded = loads("musicctl.phone")
    assert loaded("musicctl.phone.transport")
    for module in ("server", "commands", "query", "cli"):
        assert not loaded(f"musicctl.{module}")

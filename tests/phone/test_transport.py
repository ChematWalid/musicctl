"""HTTP for the phone: slow, long and strange requests, and what the log says."""

from __future__ import annotations

import contextlib
import http.client
import logging
import socket
import time
from collections.abc import Iterator

import pytest

from musicctl.core.config import MusicConfig
from musicctl.phone import PhoneServer, asked, endpoints, patience, transport
from musicctl.phone.limits import TRIES, Connections, Limit
from tests.conftest import wait_for
from tests.phone.asking import PASSWORD, api_of, get, proof, running, target


@pytest.fixture
def server(cfg: MusicConfig) -> Iterator[PhoneServer]:
    with running(api_of(cfg)) as server:
        yield server


def connect(server: PhoneServer) -> socket.socket:
    return socket.create_connection(("127.0.0.1", server.server_port), timeout=10)


def is_closed(connection: socket.socket) -> bool:
    """Whether the server ended it; on Windows it may be reset."""
    try:
        return connection.recv(1024) == b""
    except ConnectionError:
        return True


def test_it_listens_on_this_computer_only(server: PhoneServer) -> None:
    assert server.server_address[0] == "127.0.0.1"


def test_an_answer_says_what_it_is(server: PhoneServer) -> None:
    response, body = get(server, target("ping", f="json"))
    assert response.status == 200 and b'"ok"' in body
    assert response.headers["Content-Type"].startswith("application/json")
    assert response.headers["Server"] == "musicctl"
    assert not [name for name in response.headers if name.lower().startswith("access-control")]


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "OPTIONS"])
def test_there_is_only_get(server: PhoneServer, method: str) -> None:
    response, _body = get(server, target("ping"), method)
    assert response.status == 501


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_a_web_page_cannot_use_up_the_tries(server: PhoneServer, site: str) -> None:
    for _ in range(TRIES.each + 1):
        assert get(server, target("ping", proof(password="wrong")), Sec_Fetch_Site=site)[0].status == 403
    assert b'"ok"' in get(server, target("ping", f="json"))[1]
    assert get(server, target("ping"), Sec_Fetch_Site="none")[0].status == 200, "somebody typed it"


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8766", "ts.net.evil.example", "[", ""])
def test_a_page_whose_name_leads_here_cannot_use_up_the_tries(server: PhoneServer, host: str) -> None:
    """Browsers say where a request comes from only to https and to this computer by its own name."""
    for _ in range(TRIES.each + 1):
        assert get(server, target("ping", proof(password="wrong")), Host=host)[0].status == 403
    assert b'"ok"' in get(server, target("ping", f="json"))[1]


@pytest.mark.parametrize(
    "host",
    [
        *("127.0.0.1:8766", "192.168.1.5:8766", "[::1]:8766", "localhost", "pc:8766", "PC.local.", "pc.lan"),
        *("pc.fritz.box", "pc.home.arpa", "my-pc.my-tailnet.ts.net"),
    ],
)
def test_the_app_may_call_this_computer_by_its_address_or_its_name(server: PhoneServer, host: str) -> None:
    assert get(server, target("ping"), Host=host)[0].status == 200


def test_the_internet_gets_nothing_through_tailscale_funnel(server: PhoneServer) -> None:
    """Not even with the right password, and it cannot use up the tries either."""
    for password in (PASSWORD, *["wrong"] * (TRIES.each + 1)):
        login = proof(password=password)
        response, body = get(server, target("ping", login), Tailscale_Funnel_Request="?1")
        assert (response.status, b"subsonic" in body) == (403, False)
    assert get(server, target("ping"), Tailscale_User_Login="me")[0].status == 200, (
        "through `tailscale serve`"
    )


def test_one_connection_answers_several_requests(server: PhoneServer) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    connection.connect()
    first = connection.sock
    for _ in range(3):
        connection.request("GET", target("ping"))
        assert b"ok" in connection.getresponse().read()
    assert connection.sock is first
    connection.close()


def test_an_unexpected_fault_ends_one_connection_and_says_where_it_was(
    server: PhoneServer, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(request: asked.Asked) -> dict[str, object]:
        raise RuntimeError(request.params.get("s"))

    monkeypatch.setitem(endpoints.ENDPOINTS, "getUser", asked.Endpoint(broken))
    with pytest.raises((http.client.HTTPException, ConnectionError)):
        get(server, target("getUser", proof(salt="overheard")))
    wait_for(lambda: "RuntimeError in" in caplog.text)
    assert "overheard" not in caplog.text
    assert get(server, target("ping"))[0].status == 200


def test_a_request_that_never_ends_is_ended(server: PhoneServer, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each byte comes soon enough, the request does not."""
    monkeypatch.setattr(patience, "REQUEST_SECONDS", 0.3)
    with connect(server) as connection:
        connection.sendall(b"GET /rest/ping HTTP/1.1\r\n")
        connection.settimeout(0.05)
        begun = time.monotonic()
        while time.monotonic() - begun < 5:
            try:
                if connection.recv(1024) == b"":
                    break
                connection.sendall(b"X")
            except TimeoutError:
                connection.sendall(b"X")
            except ConnectionError:
                break
        assert time.monotonic() - begun < 4


def test_somebody_who_says_nothing_has_to_go(server: PhoneServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(patience, "IDLE_SECONDS", 0.2)
    with connect(server) as connection:
        assert is_closed(connection)


def test_a_request_that_is_too_long_gets_no_answer(server: PhoneServer) -> None:
    """Python itself would take these headers: there are few of them, and none is long."""
    headers = b"".join(b"X-%d: %s\r\n" % (number, b"x" * 1000) for number in range(50))
    assert len(headers) > patience.MAX_REQUEST_BYTES
    with connect(server) as connection:
        with contextlib.suppress(ConnectionError):
            connection.sendall(f"GET {target('ping')} HTTP/1.1\r\n".encode() + headers + b"\r\n")
        assert is_closed(connection)
    assert get(server, target("ping"))[0].status == 200


def test_one_connection_too_many_is_closed(server: PhoneServer) -> None:
    server._connections = Connections(Limit(each=1, all=1))
    with connect(server) as first:
        first.sendall(b"GET ")
        wait_for(lambda: bool(server._connections._open))
        with connect(server) as second:
            assert is_closed(second)
    wait_for(lambda: not server._connections._open)
    assert get(server, target("ping"))[0].status == 200


def test_the_log_never_has_what_was_asked(server: PhoneServer, caplog: pytest.LogCaptureFixture) -> None:
    secret = proof(salt="overheard")
    with caplog.at_level(logging.DEBUG, "musicctl"):
        get(server, target("ping", secret))
        get(server, target("ping", secret), "POST")
        get(server, target("nothing", secret | {"u": "overheard"}))
        with connect(server) as connection:
            connection.sendall(b"overheard overheard overheard overheard\r\n\r\n")
            answer = connection.recv(65536)
        wait_for(lambda: caplog.text.count("phone:") >= 4)
    assert "overheard" not in caplog.text + answer.decode()


def test_the_time_to_send_begins_with_the_answer(
    server: PhoneServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is not what was left of the time for the request."""
    monkeypatch.setattr(transport, "SEND_SECONDS", 5.0)
    monkeypatch.setattr(patience, "REQUEST_SECONDS", 0.01)
    assert get(server, target("ping"))[0].status == 200

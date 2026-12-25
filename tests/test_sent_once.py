"""A request whose answer never came may have done its work: it is not sent again where twice does harm."""

from __future__ import annotations

import re
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest

from musicctl.core.config import MusicConfig
from musicctl.errors import MusicctlError
from musicctl.history import HISTORY
from musicctl.history.base import Play
from musicctl.history.scrobble import load_cursors, scrobble
from musicctl.sinks import http
from musicctl.sinks.subsonic import SubsonicClient


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http, "BACKOFF_SECONDS", 0.0)


def whole_request(connection: socket.socket) -> bytes:
    """Its body too: Windows resets a connection that is closed with something unread."""
    received = b""
    while chunk := connection.recv(65536):
        received += chunk
        head, blank, body = received.partition(b"\r\n\r\n")
        length = re.search(rb"(?i)content-length: (\d+)", head)
        if blank and len(body) >= (int(length[1]) if length else 0):
            break
    return received


@contextmanager
def server_that_answers(answer: bytes) -> Iterator[tuple[str, list[bytes]]]:
    """
    Its address and the requests that reached it; each is cut off after `answer`.

    Its thread ends before the socket is closed: one that still waits there would take the connections of the next
    server whose socket gets the same number.
    """
    requests: list[bytes] = []
    ended = threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as server:

        def serve() -> None:
            while True:
                connection, _ = server.accept()
                if ended.is_set():
                    connection.close()
                    return
                with connection:
                    requests.append(whole_request(connection))
                    connection.sendall(answer)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.getsockname()[1]}", requests
        finally:
            ended.set()
            socket.create_connection(server.getsockname()).close()
            thread.join()


def status(code: int) -> bytes:
    return f"HTTP/1.1 {code} X\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()


@pytest.mark.parametrize(
    ("method", "answer", "times"),
    [
        ("POST", b"", 1),
        ("POST", status(502), 1),
        ("POST", status(504), 1),
        ("POST", status(503), http.MAX_ATTEMPTS),
        ("POST", status(429), http.MAX_ATTEMPTS),
        ("GET", b"", http.MAX_ATTEMPTS),
        ("DELETE", b"", http.MAX_ATTEMPTS),
        ("GET", status(502), http.MAX_ATTEMPTS),
    ],
)
def test_only_what_does_no_harm_twice_is_repeated(method: str, answer: bytes, times: int) -> None:
    with server_that_answers(answer) as (url, requests), pytest.raises(MusicctlError):
        http.request_json(method, url + "/x", body={"a": 1} if method == "POST" else None)
    assert len(requests) == times


@pytest.mark.parametrize(
    ("answer", "unknown"), [(b"", True), (status(502), True), (status(503), False), (status(400), False)]
)
def test_it_is_said_whether_it_may_have_worked(answer: bytes, unknown: bool) -> None:
    with server_that_answers(answer) as (url, _), pytest.raises(MusicctlError) as caught:
        http.request_json("POST", url + "/x", body={})
    assert isinstance(caught.value, http.UnknownOutcomeError) == unknown


def test_what_reached_nobody_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    waited: list[float] = []
    monkeypatch.setattr("musicctl.sinks.http.time.sleep", waited.append)
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
    with pytest.raises(MusicctlError) as caught:
        http.request_json("POST", f"http://127.0.0.1:{port}/x", body={})
    assert len(waited) == http.MAX_ATTEMPTS - 1
    assert not isinstance(caught.value, http.UnknownOutcomeError)


@pytest.mark.parametrize(("playlist_id", "times"), [("", 1), ("p1", http.MAX_ATTEMPTS)])
def test_a_playlist_on_a_server_is_not_made_twice(playlist_id: str, times: int) -> None:
    """To replace one twice does no harm. Subsonic changes with GET."""
    with server_that_answers(b"") as (url, requests), pytest.raises(MusicctlError):
        SubsonicClient(url, "me", "x").replace_playlist("Mix", playlist_id, ["s1"])
    assert len(requests) == times


START = datetime(2026, 3, 1, 10, tzinfo=UTC)


class Service:
    """Takes plays, and can lose the answer after it took some of them."""

    name = "listenbrainz"
    local = False

    def __init__(self) -> None:
        self.has: list[datetime] = []
        self.takes_before_silence: int | None = None
        self.asked = 0

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        self.asked += 1
        return [Play(at, "A", "Corrected by the service") for at in self.has if since is None or at > since]

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        if self.takes_before_silence is not None:
            self.has += [play.played_at for play in plays[: self.takes_before_silence]]
            raise http.UnknownOutcomeError("timed out")
        self.has += [play.played_at for play in plays]
        return len(plays)


class Player:
    """The plays of this computer."""

    name = "cliamp"
    local = True

    def __init__(self) -> None:
        self.minutes = [0, 5, 10]

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        times = [START + timedelta(minutes=minute) for minute in self.minutes]
        return [
            Play(at, "A", f"Song {at.minute}", duration=200) for at in times if since is None or at > since
        ]


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> Service:
    found = Service()
    monkeypatch.setitem(HISTORY._items, "listenbrainz", found)
    return found


@pytest.fixture
def player(monkeypatch: pytest.MonkeyPatch) -> Player:
    found = Player()
    monkeypatch.setitem(HISTORY._items, "cliamp", found)
    return found


@pytest.mark.parametrize("taken", [0, 2, 3])
def test_no_play_is_sent_twice_after_a_lost_answer(
    cfg: MusicConfig, service: Service, player: Player, taken: int
) -> None:
    service.takes_before_silence = taken
    [lost] = scrobble(cfg, ["listenbrainz"])
    assert lost.error and lost.submitted == 0
    service.takes_before_silence = None
    player.minutes.append(15)
    [done] = scrobble(cfg, ["listenbrainz"])
    assert not done.error
    assert sorted(service.has) == [START + timedelta(minutes=minute) for minute in (0, 5, 10, 15)]
    assert service.asked == 1
    [nothing] = scrobble(cfg, ["listenbrainz"])
    assert nothing.pending == 0 and service.asked == 1
    assert set(load_cursors(cfg)) == {"listenbrainz"}


def test_the_plays_wait_while_it_cannot_be_asked(
    cfg: MusicConfig, service: Service, player: Player, monkeypatch: pytest.MonkeyPatch
) -> None:
    service.takes_before_silence = 3
    scrobble(cfg, ["listenbrainz"])
    service.takes_before_silence = None

    def refuse(*_: object) -> list[Play]:
        raise MusicctlError("not now")

    with monkeypatch.context() as patch:
        patch.setattr(service, "plays", refuse)
        [waiting] = scrobble(cfg, ["listenbrainz"])
    assert waiting.error == "not now" and len(service.has) == 3
    [done] = scrobble(cfg, ["listenbrainz"])
    assert not done.error and len(service.has) == 3


def test_a_crash_while_plays_are_sent_is_a_lost_answer_too(
    cfg: MusicConfig, service: Service, player: Player, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stop(_: MusicConfig, plays: list[Play]) -> int:
        service.has += [play.played_at for play in plays]
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(service, "submit", stop)
        with pytest.raises(KeyboardInterrupt):
            scrobble(cfg, ["listenbrainz"])
    scrobble(cfg, ["listenbrainz"])
    assert len(service.has) == 3

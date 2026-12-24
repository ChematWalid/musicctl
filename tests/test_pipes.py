"""Named pipes of Windows: a program that answers late, too much, or not at all."""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from musicctl.platform.ipc import address, connect, waits

if sys.platform != "win32":
    pytest.skip("named pipes are for Windows", allow_module_level=True)

from multiprocessing.connection import Listener

type Answer = Callable[[Any], object]


@pytest.fixture
def program(tmp_path: Path) -> Iterator[Callable[[Answer], Path]]:
    """Starts a program that does something with one client."""
    listeners = []

    def start(answer: Answer) -> Path:
        listener = Listener(str(address(tmp_path)), "AF_PIPE")
        listeners.append(listener)
        threading.Thread(target=lambda: answer(listener.accept()), daemon=True).start()
        return address(tmp_path)

    yield start
    for listener in listeners:
        listener.close()


def test_nobody_waits(tmp_path: Path) -> None:
    assert not waits(address(tmp_path))
    with pytest.raises(FileNotFoundError):
        connect(address(tmp_path), 0.1)


def test_an_answer_is_read_in_parts_and_then_comes_the_end(program: Callable[[Answer], Path]) -> None:
    def answer(client: Any) -> None:
        client.send_bytes(client.recv_bytes().upper())
        client.close()

    place = program(answer)
    assert waits(place) and waits(place), "to look takes nobody's place"
    with closing(connect(place, 5)) as connection:
        connection.sendall(b"hello")
        assert (connection.recv(2), connection.recv(99)) == (b"HE", b"LLO")
        assert connection.recv(99) == connection.recv(99) == b""


def test_without_an_answer_the_time_runs_out_and_a_late_one_still_comes(
    program: Callable[[Answer], Path],
) -> None:
    go_on = threading.Event()

    def answer(client: Any) -> None:
        go_on.wait(10)
        client.send_bytes(b"late")
        time.sleep(1)

    with closing(connect(program(answer), 0.1)) as connection:
        for _ in range(2):
            with pytest.raises(TimeoutError):
                connection.recv(99)
        go_on.set()
        connection.settimeout(5)
        assert connection.recv(99) == b"late"


def test_one_that_reads_nothing_until_its_answers_are_taken_gets_everything(
    program: Callable[[Answer], Path],
) -> None:
    many, got = b"x" * 1_000_000, []

    def answer(client: Any) -> None:
        """That is more than the pipe holds: it ends when somebody has read it."""
        client.send_bytes(many)
        while sum(map(len, got)) < len(many):
            got.append(client.recv_bytes())
        client.send_bytes(b"!")
        time.sleep(1)

    with closing(connect(program(answer), 5)) as connection:
        connection.sendall(many)
        received = b""
        while not received.endswith(b"!"):
            received += connection.recv(65536)
    assert received == many + b"!" and b"".join(got) == many


def test_it_ends_while_somebody_waits(program: Callable[[Answer], Path]) -> None:
    """Here it waits without a limit."""

    def answer(client: Any) -> None:
        time.sleep(0.2)
        client.close()

    with closing(connect(program(answer))) as connection:
        assert connection.recv(99) == b""
        with pytest.raises(OSError):
            connection.sendall(b"x")

"""How much one address, and all of them together, may ask for."""

from __future__ import annotations

import threading
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass

from .refusal import WRONG_LOGIN, Refusal


@dataclass(frozen=True)
class Limit:
    """What is allowed for each address, and in all."""

    each: int
    all: int


TRIES = Limit(each=5, all=100)
TRIES_SECONDS = 20.0
CONNECTIONS = Limit(each=24, all=48)


class Tries:
    """
    Wrong logins of the last `TRIES_SECONDS`.

    No more than the limit for all are kept, however many addresses there are.
    """

    def __init__(self, limit: Limit = TRIES, clock: Callable[[], float] = time.monotonic) -> None:
        self._limit, self._clock = limit, clock
        self._wrong: deque[tuple[float, str]] = deque(maxlen=limit.all)
        self._lock = threading.Lock()

    def check(self, address: str, login: Callable[[], None]) -> None:
        """
        Try the `login` of `address`, one at a time: guesses that come at once are counted like others.

        Raises:
            Refusal: What `login` raises, or that `address` has to wait, even with the right login.
        """
        with self._lock:
            if self._too_many(address):
                raise Refusal(WRONG_LOGIN, "Too many wrong tries. Wait a moment.")
            try:
                login()
            except Refusal as exc:
                if exc.code == WRONG_LOGIN:
                    self._wrong.append((self._clock(), address))
                raise

    def _too_many(self, address: str) -> bool:
        while self._wrong and self._wrong[0][0] <= self._clock() - TRIES_SECONDS:
            self._wrong.popleft()
        own = sum(tried == address for _at, tried in self._wrong)
        return own >= self._limit.each or len(self._wrong) >= self._limit.all


class Connections:
    """Those that are open now."""

    def __init__(self, limit: Limit = CONNECTIONS) -> None:
        self._limit = limit
        self._open: Counter[str] = Counter()
        self._lock = threading.Lock()

    def take(self, address: str) -> bool:
        """Count one more of `address`; False when there are enough."""
        with self._lock:
            if self._open[address] >= self._limit.each or self._open.total() >= self._limit.all:
                return False
            self._open[address] += 1
            return True

    def release(self, address: str) -> None:
        """One that `take` counted has ended."""
        with self._lock:
            self._open[address] -= 1
            if not self._open[address]:
                del self._open[address]

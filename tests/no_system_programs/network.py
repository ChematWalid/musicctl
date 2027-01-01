"""No test asks the network, also not in a Tarab that it starts: only programs of this computer answer."""

from __future__ import annotations

import ipaddress
import os
import socket
import sys
from pathlib import Path
from typing import Any

ATTEMPTS = "TARAB_TEST_ATTEMPTS"
"""The variable with the file in which each attempt is noted: who made it may be a thread, or another process."""
LOOKS_UP = ("socket.getaddrinfo", "socket.gethostbyname")
REACHES = ("socket.connect", "socket.sendto")


class NetworkError(BaseException):
    """No `Exception`: Tarab would take it for a computer that is offline, and the test would go on."""


def _is_here(host: str) -> bool:
    if host in ("", "localhost", socket.gethostname()):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_number(host: str) -> bool:
    try:
        return bool(ipaddress.ip_address(host))
    except ValueError:
        return False


def _asked(event: str, args: tuple[Any, ...]) -> str:
    """The host that is asked for ("": none outside of this computer)."""
    if event in LOOKS_UP:
        host = os.fsdecode(args[0] or "")
        return "" if _is_here(host) or _is_number(host) else host
    if event not in REACHES or not isinstance(args[1], tuple):
        return ""
    only_finds_the_way = event == "socket.connect" and args[0].type == socket.SOCK_DGRAM
    return "" if only_finds_the_way or _is_here(str(args[1][0])) else str(args[1][0])


def refuse(event: str, args: tuple[Any, ...]) -> None:
    """For `sys.addaudithook`. Raises `NetworkError`, and notes it."""
    if not event.startswith("socket.") or not (place := os.environ.get(ATTEMPTS)):
        return
    if host := _asked(event, args):
        with Path(place).open("a", encoding="utf-8") as attempts:
            attempts.write(f"{host}, by {' '.join(sys.argv)[:200]}\n")
        raise NetworkError(f"A test asks {host}: give it a made-up answer")

"""Asking the server for the phone as an app does."""

from __future__ import annotations

import hashlib
import http.client
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlencode
from xml.etree import ElementTree

from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.phone import Api, Library, Login, PhoneServer

USER, PASSWORD = "musicctl", "made-up-for-tests"
LOGIN = Login(USER, PASSWORD)
XML = "{http://subsonic.org/restapi}"


def proof(user: str = USER, password: str = PASSWORD, salt: str = "c19b2d") -> dict[str, str]:
    """The login of the apps."""
    token = hashlib.md5((password + salt).encode()).hexdigest()
    return {"u": user, "t": token, "s": salt, "v": "1.15.0", "c": "Test"}


def target(endpoint: str, login: dict[str, str] | None = None, **params: Any) -> str:
    query = urlencode((proof() if login is None else login) | params, doseq=True)
    return f"/rest/{endpoint}?{query}"


def api_of(cfg: MusicConfig) -> Api:
    return Api(LOGIN, Library(open_app(cfg)))


def ask(api: Api, endpoint: str, login: dict[str, str] | None = None, **params: Any) -> dict[str, Any]:
    """What is inside of the JSON answer."""
    answer = api.answer(target(endpoint, login, **{"f": "json"} | params), "127.0.0.1")
    assert answer.kind.startswith("application/json")
    inside: dict[str, Any] = json.loads(answer.body)["subsonic-response"]
    return inside


def ask_xml(api: Api, endpoint: str, **params: Any) -> ElementTree.Element:
    answer = api.answer(target(endpoint, **params), "127.0.0.1")
    assert answer.kind.startswith("text/xml")
    return ElementTree.fromstring(answer.body)


@contextmanager
def running(api: Api) -> Iterator[PhoneServer]:
    server = PhoneServer(api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def get(
    server: PhoneServer, path: str, method: str = "GET", **headers: str
) -> tuple[http.client.HTTPResponse, bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    try:
        connection.request(method, path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        response = connection.getresponse()
        return response, response.read()
    finally:
        connection.close()

"""
HTTP for an `Api`: only `GET`, from a limited number of connections.

Nothing of a request gets into the log but how it was answered: its address holds the login.
"""

from __future__ import annotations

import io
import logging
import socket
import sys
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .answers import Answer
from .api import Api
from .limits import Connections
from .patience import PatientReader

log = logging.getLogger("musicctl")

THIS_COMPUTER = "127.0.0.1"
FROM_A_PAGE = "Sec-Fetch-Site"
"""
Browsers say with it where a request comes from, and no page can change it. Apps do not send it.

Without this, any web page that is open on this computer could use up the tries for the password.
"""
OF_NO_PAGE = "none"
SEND_SECONDS = 60.0
"""How long the phone may take for one part of an answer."""


class PhoneServer(ThreadingHTTPServer):
    """HTTP server for one `Api`; every connection has its own thread."""

    daemon_threads = True

    def __init__(self, api: Api, host: str = THIS_COMPUTER, port: int = 0) -> None:
        super().__init__((host, port), _Handler)
        self.api = api
        self._connections = Connections()

    def process_request(self, request: Any, client_address: Any) -> None:
        """One connection too many is closed at once, before it costs a thread."""
        address = client_address[0]
        if not self._connections.take(address):
            log.debug("phone: too many connections.")
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._connections.release(address)
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        """Answer one connection until it ends."""
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._connections.release(client_address[0])

    def handle_error(self, request: Any, client_address: Any) -> None:
        """
        Name the fault by its kind and place: its text could hold what was asked.

        A phone that goes away, or was sent away, is no fault.
        """
        kind, _fault, trace = sys.exc_info()
        name = kind.__name__ if kind else ""
        if kind and issubclass(kind, ConnectionError | TimeoutError):
            log.debug("phone: a connection ended: %s", name)
            return
        place = traceback.extract_tb(trace)[-1]
        log.warning("phone: a request failed: %s in %s:%s", name, place.filename, place.lineno)


class _Handler(BaseHTTPRequestHandler):
    server: PhoneServer
    connection: socket.socket
    protocol_version = "HTTP/1.1"
    """Apps keep the connection open."""
    disable_nagle_algorithm = True

    def setup(self) -> None:
        """Everything is read through a `PatientReader`."""
        super().setup()
        self.rfile.close()
        self._reader = PatientReader(self.connection)
        self.rfile = io.BufferedReader(self._reader)

    def handle_one_request(self) -> None:
        """Each request has its own time and length."""
        self._reader.begin()
        super().handle_one_request()

    def do_GET(self) -> None:
        """Answer one request. A body, which `GET` does not need, is not read, so the connection ends."""
        if self.headers.get(FROM_A_PAGE, OF_NO_PAGE) not in (OF_NO_PAGE, "same-origin"):
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if "Content-Length" in self.headers or "Transfer-Encoding" in self.headers:
            self.close_connection = True
        self._send(self.server.api.answer(self.path, str(self.client_address[0])))

    def _send(self, answer: Answer) -> None:
        self.connection.settimeout(SEND_SECONDS)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", answer.kind)
        self.send_header("Content-Length", str(len(answer.body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(answer.body)

    def version_string(self) -> str:
        """Not which Python it is."""
        return "musicctl"

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """Refuse what is no request for us, without `message`, which repeats it."""
        super().send_error(code)

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        """Only the status."""
        self.log_message("%s", int(code) if isinstance(code, HTTPStatus) else code)

    def log_message(self, format: str, *args: Any) -> None:
        """Log at debug level."""
        log.debug("phone: " + format, *args)

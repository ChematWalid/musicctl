"""
HTTP for an `Api`: only `GET`, from a limited number of connections.

Nothing of a request gets into the log but how it was answered: its address holds the login.
"""

from __future__ import annotations

import io
import ipaddress
import logging
import socket
import sys
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from .answers import Answer
from .api import Api
from .attachment import Attachment
from .limits import Connections
from .patience import PatientReader
from .ranges import NoSuchPartError, part_of

log = logging.getLogger("musicctl")

THIS_COMPUTER = "127.0.0.1"
FROM_A_PAGE = "Sec-Fetch-Site"
"""
Browsers say with it where a request comes from, and no page can change it. Apps do not send it.

Without this, any web page that is open on this computer could use up the tries for the password.
"""
OF_NO_PAGE = "none"
FROM_THE_INTERNET = "Tailscale-Funnel-Request"
"""
Tailscale puts it on what `tailscale funnel` lets in from the internet, and takes it off everything else
(`ipn/ipnlocal/serve.go`). Such a request comes from this computer, so its address does not tell.
"""
SEND_SECONDS = 60.0
"""How long the phone may take for one part of an answer."""
AT_HOME = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain", ".fritz.box")
"""Names that routers and computers give in the network at home. Nobody else can have them lead here."""
BY_TAILSCALE = ".ts.net"

OF_TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def is_near(address: str) -> bool:
    """Whether nobody can have this address in the internet."""
    found = ipaddress.ip_address(address)
    return found.is_private or found in OF_TAILSCALE


def is_a_name_of_ours(host: str) -> bool:
    """
    Whether a `Host` header names this computer by its address, or as only its owner can call it.

    Whoever has a name in the internet can have it lead to this computer, for a web page that is open here.
    """
    try:
        name = (urlsplit(f"//{host}").hostname or "").removesuffix(".")
        if name.endswith((*AT_HOME, BY_TAILSCALE)):
            return True
        has_no_dot = bool(name) and not set(".:") & set(name)
        return has_no_dot or bool(ipaddress.ip_address(name))
    except ValueError:
        return False


class PhoneServer(ThreadingHTTPServer):
    """HTTP server for one `Api`; every connection has its own thread."""

    daemon_threads = True
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")
    """On Windows it would let two programs listen on one port."""

    def __init__(self, api: Api, host: str = THIS_COMPUTER, port: int = 0) -> None:
        super().__init__((host, port), _Handler)
        self.api = api
        self.ended = False
        self._connections = Connections()

    def server_close(self) -> None:
        """
        A phone that is connected gets no more answers either: its login may be the old one.

        The song that is on its way still arrives.
        """
        self.ended = True
        super().server_close()

    def verify_request(self, request: Any, client_address: Any) -> bool:
        """Only from this computer, a network at home or Tailscale, whatever a router lets through."""
        return is_near(client_address[0])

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

    def _is_from_outside(self) -> bool:
        """From a web page or the internet: refused before it counts as a try. Every browser sends `Host`."""
        page = self.headers.get(FROM_A_PAGE, OF_NO_PAGE)
        return (
            page not in (OF_NO_PAGE, "same-origin")
            or FROM_THE_INTERNET in self.headers
            or not is_a_name_of_ours(self.headers.get("Host", THIS_COMPUTER))
        )

    def do_GET(self) -> None:
        """Answer one request. A body, which `GET` does not need, is not read, so the connection ends."""
        if self.server.ended:
            self.close_connection = True
            return
        if self._is_from_outside():
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if "Content-Length" in self.headers or "Transfer-Encoding" in self.headers:
            self.close_connection = True
        found = self.server.api.answer(self.path, str(self.client_address[0]))
        self.connection.settimeout(SEND_SECONDS)
        if isinstance(found, Attachment):
            self._send_file(found)
        else:
            self._send(found)

    def _send_file(self, file: Attachment) -> None:
        """All of `file`, or the part that was asked for, unless that was a part of an older one (`If-Range`)."""
        asked = self.headers.get("Range", "") if self.headers.get("If-Range", file.tag) == file.tag else ""
        try:
            part = part_of(asked, file.size)
        except NoSuchPartError:
            self._begin(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, file.kind, 0)
            self.send_header("Content-Range", f"bytes */{file.size}")
            self.end_headers()
            return
        start, stop = part or (0, file.size)
        self._begin(HTTPStatus.PARTIAL_CONTENT if part else HTTPStatus.OK, file.kind, stop - start)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", file.tag)
        if part:
            self.send_header("Content-Range", f"bytes {start}-{stop - 1}/{file.size}")
        self.end_headers()
        for data in file.parts(start, stop):
            self.wfile.write(data)

    def _send(self, answer: Answer) -> None:
        self._begin(HTTPStatus.OK, answer.kind, len(answer.body))
        self.end_headers()
        self.wfile.write(answer.body)

    def _begin(self, status: HTTPStatus, kind: str, length: int) -> None:
        """What every answer begins with."""
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")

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

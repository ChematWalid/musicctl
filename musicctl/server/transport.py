"""
HTTP for one `Service`: requests by POST, events as a stream.

Any web page can send requests to localhost and any name can be made to resolve to it, so a
request needs the random token, a Host header that is an address or `localhost`, and no Origin.
The event stream (`GET /events`) asks for the same.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import logging
import queue
import secrets
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from .service import Service

log = logging.getLogger("musicctl")


MAX_REQUEST_BYTES = 1024 * 1024
IDLE_SECONDS = 60
HEARTBEAT_SECONDS = 15.0
CLIENT_HEADER = "X-Musicctl-Client"


class RpcServer(ThreadingHTTPServer):
    """HTTP server for one `Service`; every connection has its own thread."""

    daemon_threads = True

    def __init__(self, service: Service, host: str = "127.0.0.1", port: int = 0) -> None:
        super().__init__((host, port), _Handler)
        self.service = service
        self.token = secrets.token_urlsafe(32)

    @property
    def url(self) -> str:
        """Address for clients on this computer."""
        host = str(self.server_address[0])
        return f"http://{'127.0.0.1' if host == '0.0.0.0' else host}:{self.server_port}/"


def _is_address(host: str) -> bool:
    """Whether a Host header names an IP address or localhost: a rebound DNS name is neither."""
    try:
        name = urlsplit(f"//{host}").hostname or ""
        return name == "localhost" or bool(ipaddress.ip_address(name))
    except ValueError:
        return False


class _Handler(BaseHTTPRequestHandler):
    server: RpcServer
    protocol_version = "HTTP/1.1"
    """Clients may keep the connection open."""
    disable_nagle_algorithm = True
    timeout = IDLE_SECONDS

    def _refusal(self) -> tuple[HTTPStatus, str] | None:
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if "Origin" in self.headers or not _is_address(self.headers.get("Host", "")):
            return HTTPStatus.FORBIDDEN, "Requests from web pages are refused"
        if not hmac.compare_digest(token.encode(), self.server.token.encode()):
            return HTTPStatus.UNAUTHORIZED, "Send the token: Authorization: Bearer TOKEN"
        return None

    def _body_refusal(self) -> tuple[HTTPStatus, str] | None:
        if self.headers.get_content_type() != "application/json":
            return HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Send application/json"
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit()) or "Transfer-Encoding" in self.headers:
            return HTTPStatus.LENGTH_REQUIRED, "Send a Content-Length"
        if len(length) > 10 or int(length) > MAX_REQUEST_BYTES:
            return HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"At most {MAX_REQUEST_BYTES} bytes"
        return None

    def do_POST(self) -> None:
        """
        Answer one JSON-RPC request or batch.

        The body of a refused request was not read, so the connection ends.
        """
        refusal = self._refusal() or self._body_refusal()
        if refusal is not None:
            self.close_connection = True
            self._send(refusal[0], {"error": refusal[1]})
            return
        body = self.rfile.read(int(self.headers["Content-Length"]))
        response = self.server.service.answer(body, self.headers.get(CLIENT_HEADER, ""))
        self._send(HTTPStatus.OK if response is not None else HTTPStatus.NO_CONTENT, response)

    def do_GET(self) -> None:
        """
        Send events (Server-Sent Events) until the client or the server goes away.

        Writing fails when the client is gone.
        """
        self.close_connection = True
        refusal = self._refusal()
        if refusal is None and self.path != "/events":
            refusal = HTTPStatus.NOT_FOUND, "There is only /events"
        if refusal is not None:
            self._send(refusal[0], {"error": refusal[1]})
            return
        events = self.server.service.hub.subscribe()
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                try:
                    event = events.get(timeout=HEARTBEAT_SECONDS)
                except queue.Empty:
                    self.wfile.write(b":\n\n")
                    continue
                if event is None:
                    return
                self.wfile.write(f"data: {json.dumps(event, default=str)}\n\n".encode())
        except OSError as exc:
            log.debug("serve: an event client is gone: %s", exc)
        finally:
            self.server.service.hub.unsubscribe(events)

    def _send(self, status: HTTPStatus, payload: Any) -> None:
        body = (
            b""
            if payload is None
            else json.dumps(payload, ensure_ascii=False, default=str).encode(errors="replace")
        )
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """
        Refuse what is no request, without the text of `message`, which repeats it.

        It may be the rest of a body that was longer than its Content-Length said.
        """
        super().send_error(code)

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        """Only the status: the first line may be no request, see `send_error`."""
        self.log_message("%s", int(code) if isinstance(code, HTTPStatus) else code)

    def log_message(self, format: str, *args: Any) -> None:
        """Log requests at debug level."""
        log.debug("serve: " + format, *args)

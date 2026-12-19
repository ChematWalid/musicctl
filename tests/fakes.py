"""Shared test doubles."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlparse


class FakeServer:
    """Records requests; `routes[(method, path)]` returns the JSON body to send."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, dict[str, list[str]], Any]] = []
        self.routes: dict[tuple[str, str], Any] = {}

    def handler(self) -> type[BaseHTTPRequestHandler]:
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self) -> None:
                url = urlparse(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode()
                is_form = "urlencoded" in self.headers.get("Content-Type", "")
                body = (parse_qs(raw) if is_form else json.loads(raw)) if length else None
                server.requests.append((self.command, url.path, parse_qs(url.query), body))
                payload = server.routes.get((self.command, url.path), {})
                if callable(payload):
                    payload = payload(parse_qs(url.query))
                status = payload.pop("__status__", 200) if isinstance(payload, dict) else 200
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_DELETE = _serve

            def log_message(self, *args: object) -> None:
                pass

        return Handler

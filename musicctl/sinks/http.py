"""Minimal JSON-over-HTTP client for server sinks (stdlib only)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ..errors import MusicctlError

TIMEOUT_SECONDS = 30


def build_url(base: str, path: str, params: list[tuple[str, str]] | None = None) -> str:
    """`base` + `path` with repeated query parameters allowed."""
    url = base.rstrip("/") + path if path else base
    return f"{url}?{urllib.parse.urlencode(params)}" if params else url


def request_json(method: str, url: str, headers: dict[str, str] | None = None, body: Any = None) -> Any:
    """
    Send a request and decode a JSON response (None for empty bodies).

    Raises:
        MusicctlError: On connection errors, HTTP errors or invalid JSON.
    """
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method, headers={"Accept": "application/json", **(headers or {})}
    )
    if data is not None:
        req.add_header("Content-Type", "application/json")
    safe_url = url.split("?", 1)[0]
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise MusicctlError(f"{method} {safe_url} failed: HTTP {exc.code} {exc.reason}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise MusicctlError(f"{method} {safe_url} failed: {exc}") from exc
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MusicctlError(f"{method} {safe_url} returned invalid JSON: {exc}") from exc

"""Minimal JSON-over-HTTP client for server sinks (stdlib only)."""

from __future__ import annotations

import http.client
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ..errors import MusicctlError

TIMEOUT_SECONDS = 30

log = logging.getLogger("musicctl")


def build_url(base: str, path: str, params: list[tuple[str, str]] | None = None) -> str:
    """`base` + `path` with repeated query parameters allowed."""
    url = base.rstrip("/") + path if path else base
    return f"{url}?{urllib.parse.urlencode(params)}" if params else url


RETRY_STATUSES = frozenset({429, 502, 503, 504})
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 2.0


def _retry_delay(exc: urllib.error.HTTPError, attempt: int) -> float:
    """Server-requested `Retry-After` (seconds, capped at 60) or exponential backoff."""
    header = exc.headers.get("Retry-After", "") if exc.headers else ""
    return min(60.0, float(header)) if header.isdigit() else BACKOFF_SECONDS * 2 ** (attempt - 1)


def _send(req: urllib.request.Request, method: str, safe_url: str) -> bytes:
    """
    Perform the request, retrying rate limits, unavailable servers and timeouts.

    A connection may also be lost in the middle of an answer.
    """
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                return bytes(resp.read())
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_STATUSES or attempt == MAX_ATTEMPTS:
                raise MusicctlError(f"{method} {safe_url} failed: HTTP {exc.code} {exc.reason}") from exc
            delay = _retry_delay(exc, attempt)
        except (OSError, http.client.HTTPException) as exc:
            if attempt == MAX_ATTEMPTS:
                raise MusicctlError(f"{method} {safe_url} failed: {exc}") from exc
            delay = BACKOFF_SECONDS * 2 ** (attempt - 1)
        log.debug(
            "%s %s: retrying in %.0fs (attempt %d/%d)", method, safe_url, delay, attempt + 1, MAX_ATTEMPTS
        )
        time.sleep(delay)
    raise AssertionError("unreachable")


def get_bytes(url: str, headers: dict[str, str]) -> bytes | None:
    """
    Download `url`; None when the server answers that it does not exist (404).

    Raises:
        MusicctlError: On connection errors and other HTTP errors.
    """
    try:
        return _send(urllib.request.Request(url, headers=headers), "GET", url.split("?", 1)[0])
    except MusicctlError as exc:
        if isinstance(exc.__cause__, urllib.error.HTTPError) and exc.__cause__.code == 404:
            return None
        raise


def request_json(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: Any = None,
    form: dict[str, str] | None = None,
) -> Any:
    """
    Send a request (with a JSON `body` or URL-encoded `form`) and decode a JSON response (None for empty bodies).

    Raises:
        MusicctlError: On connection errors, HTTP errors or invalid JSON.
    """
    data = json.dumps(body).encode() if body is not None else None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(
        url, data=data, method=method, headers={"Accept": "application/json", **(headers or {})}
    )
    if data is not None:
        kind = "application/json" if form is None else "application/x-www-form-urlencoded"
        req.add_header("Content-Type", kind)
    safe_url = url.split("?", 1)[0]
    raw = _send(req, method, safe_url)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MusicctlError(f"{method} {safe_url} returned invalid JSON: {exc}") from exc

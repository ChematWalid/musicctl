"""Minimal JSON-over-HTTP client for server sinks (stdlib only)."""

from __future__ import annotations

import http.client
import json
import logging
import socket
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


def _shown(url: str) -> str:
    """`url` as it may be printed and logged: what follows the question mark can be a login. Raises `MusicctlError`."""
    safe = url.split("?", 1)[0]
    try:
        parts = urllib.parse.urlsplit(url)
        usable = parts.scheme in ("http", "https") and parts.hostname and "@" not in parts.netloc
    except ValueError:
        usable = False
    if not usable or not url.isascii() or not url.isprintable() or " " in url:
        place = safe.rpartition("@")[2]
        raise MusicctlError(
            f"This is not a web address that musicctl can use: {place}", action="edit_settings"
        )
    return safe


def _refused(method: str, safe_url: str, exc: urllib.error.HTTPError) -> str:
    """What to tell. For a server that is busy or has a fault, neither the address nor the method matters."""
    if exc.code in RETRY_STATUSES or exc.code >= 500:
        name = urllib.parse.urlsplit(safe_url).hostname or safe_url
        return f"{name} does not answer properly now (HTTP {exc.code}: {exc.reason}). Try again later"
    return f"{method} {safe_url} failed: HTTP {exc.code} {exc.reason}"


class UnknownOutcomeError(MusicctlError):
    """The answer never came, so what was asked for may have been done."""


NOT_DONE = frozenset({429, 503})
"""With these the server says that it has not done it."""
RETRY_STATUSES = NOT_DONE | {502, 504}
HARMLESS_TWICE = frozenset({"GET", "PUT", "DELETE"})
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 2.0


def _retry_delay(exc: urllib.error.HTTPError, attempt: int) -> float:
    """Server-requested `Retry-After` (seconds, capped at 60) or exponential backoff."""
    header = exc.headers.get("Retry-After", "") if exc.headers else ""
    return min(60.0, float(header)) if header.isdigit() else BACKOFF_SECONDS * 2 ** (attempt - 1)


def _reached_nobody(exc: Exception) -> bool:
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    return isinstance(reason, ConnectionRefusedError | socket.gaierror)


def _send(req: urllib.request.Request, method: str, safe_url: str, once: bool = False) -> bytes:
    """
    Perform the request, retrying rate limits, unavailable servers and timeouts.

    A connection may also be lost in the middle of an answer. What may be done only `once` is only sent again
    when it is certain that nothing was done; else `UnknownOutcomeError` is raised.
    """
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                return bytes(resp.read())
        except urllib.error.HTTPError as exc:
            if once and exc.code >= 500 and exc.code not in NOT_DONE:
                raise UnknownOutcomeError(_refused(method, safe_url, exc)) from exc
            if exc.code not in RETRY_STATUSES or attempt == MAX_ATTEMPTS:
                raise MusicctlError(_refused(method, safe_url, exc)) from exc
            delay = _retry_delay(exc, attempt)
        except (OSError, http.client.HTTPException) as exc:
            if once and not _reached_nobody(exc):
                raise UnknownOutcomeError(f"{method} {safe_url} failed: {exc}") from exc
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
    safe_url = _shown(url)
    try:
        return _send(urllib.request.Request(url, headers=headers), "GET", safe_url)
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
    once: bool | None = None,
) -> Any:
    """
    Send a request (with a JSON `body` or URL-encoded `form`) and decode a JSON response (None for empty bodies).

    Args:
        once: Doing it twice does harm (default: unless the `method` says that it does not).

    Raises:
        UnknownOutcomeError: If it may be done only once, and it is not known whether it was.
        MusicctlError: On connection errors, HTTP errors or invalid JSON.
    """
    safe_url = _shown(url)
    data = json.dumps(body).encode() if body is not None else None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(
        url, data=data, method=method, headers={"Accept": "application/json", **(headers or {})}
    )
    if data is not None:
        kind = "application/json" if form is None else "application/x-www-form-urlencoded"
        req.add_header("Content-Type", kind)
    raw = _send(req, method, safe_url, method not in HARMLESS_TWICE if once is None else once)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise MusicctlError(f"{method} {safe_url} returned invalid JSON: {exc}") from exc

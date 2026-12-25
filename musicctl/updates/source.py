"""Where the releases are, and reading from there. No address is ever taken from an answer."""

from __future__ import annotations

import http.client
import os
import re
import ssl
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPResponse
from pathlib import Path
from typing import IO, Any

from ..core import jobs
from ..core.progress import StepProgress
from ..errors import MusicctlError, UsageError
from ..platform.files import remove, replace
from ..platform.programs import find_program

REPOSITORY = "ChematWalid/musicctl"
SITE, API = "https://github.com", "https://api.github.com"
FILES_OF_GITHUB = ".githubusercontent.com"
"""GitHub sends who asks for a file on to a server of this name."""
ANOTHER_PLACE = "MUSICCTL_RELEASES"
"""For tests: a program on this computer that answers like GitHub."""
THIS_COMPUTER = re.compile(r"http://127\.0\.0\.1:[0-9]{1,5}")
HEADERS = {"User-Agent": "musicctl"}
TIMEOUT_SECONDS = 30
PART = 256 * 1024
TOO_MANY = (403, 429)


class NotReachedError(MusicctlError):
    """The releases cannot be asked now, as without a network."""


def _another_place() -> str:
    place = os.environ.get(ANOTHER_PLACE, "")
    if place and not THIS_COMPUTER.fullmatch(place):
        raise UsageError(f"{ANOTHER_PLACE} can only be like http://127.0.0.1:8000, a place on this computer.")
    return place


def newest_address() -> str:
    """What tells about the newest release."""
    return f"{_another_place() or API}/repos/{REPOSITORY}/releases/latest"


def file_address(version: str, name: str) -> str:
    """The file `name` of a release."""
    return f"{_another_place() or SITE}/{REPOSITORY}/releases/download/v{version}/{name}"


def page(version: str) -> str:
    """Where people read about a release."""
    return f"{SITE}/{REPOSITORY}/releases/tag/v{version}"


def _is_of_github(address: str) -> bool:
    parts = urllib.parse.urlsplit(address)
    host = parts.hostname or ""
    known = f"https://{host}" in (SITE, API) or host.endswith(FILES_OF_GITHUB)
    return parts.scheme == "https" and known


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: urllib.request.Request, fp: IO[bytes], code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        """Only to another server of GitHub, and encrypted."""
        if not _is_of_github(newurl):
            raise urllib.error.URLError("the answer leads away from GitHub")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(address: str) -> HTTPResponse:
    request = urllib.request.Request(address, headers=HEADERS)
    answer: HTTPResponse = urllib.request.build_opener(_Redirects).open(request, timeout=TIMEOUT_SECONDS)
    return answer


def _open_with_new_certificates(address: str) -> HTTPResponse:
    """
    `_open`, once more when the certificate is not known.

    A new Windows gets a certificate only when one of its own programs needs it, such as its curl.
    """
    try:
        return _open(address)
    except urllib.error.URLError as exc:
        curl = find_program("curl")
        if curl is None or not isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise
    jobs.run([curl, "--silent", "--head", address], stdin=subprocess.DEVNULL, capture_output=True)
    return _open(address)


def _why(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in TOO_MANY:
            return "it answers nobody from this network for now. Try again in an hour"
        return f"it answers {exc.code} {exc.reason}"
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    said = getattr(reason, "strerror", None) or reason
    return f"{said or type(exc).__name__}. Is this computer online"


@contextmanager
def _told() -> Iterator[None]:
    """What goes wrong on the way is a `NotReachedError`."""
    try:
        yield
    except (OSError, http.client.HTTPException) as exc:
        why = _why(exc)
        end = "?" if "Is this" in why else "."
        raise NotReachedError(f"GitHub could not be asked for musicctl: {why}{end}") from exc


def read(address: str, most: int) -> bytes:
    """What is at `address`. Raises `NotReachedError`, also when it is more than `most` bytes."""
    with _told(), _open_with_new_certificates(address) as answer:
        data = answer.read(most + 1)
    if len(data) > most:
        raise NotReachedError(
            "GitHub gave a longer answer than a release of musicctl has. Nothing was changed."
        )
    return data


def save(address: str, target: Path, size: int, progress: StepProgress) -> None:
    """
    Write what is at `address` into `target`, which is only there when all of it is.

    Args:
        size: How many bytes it has: with more or less it is another file.
        progress: Told how many bytes there are; it may end this with an exception.
    """
    part = target.with_name(f"{target.name}.part")
    done = 0
    try:
        with _told():
            answer = _open_with_new_certificates(address)
        with answer, part.open("wb") as file:
            while data := _next(answer):
                done += len(data)
                if done > size:
                    break
                file.write(data)
                progress(done, size, target.name)
        if done != size:
            raise NotReachedError(f"{target.name} did not arrive as it should be. Try again.")
        replace(part, target)
    finally:
        remove(part, missing_ok=True)


def _next(answer: HTTPResponse) -> bytes:
    with _told():
        return answer.read(PART)

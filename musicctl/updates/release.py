"""What GitHub says of a release, checked."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..errors import MusicctlError
from . import source
from .versions import is_version

MOST_ABOUT = 2 * 1024 * 1024
"""Bytes of the whole answer."""
MOST_NOTES = 20 * 1024
MOST_FILE = 300 * 1024 * 1024
DIGEST = re.compile(r"sha256:([0-9a-f]{64})")


@dataclass(frozen=True)
class File:
    """One file of a release, with its SHA-256."""

    size: int
    sha256: str


@dataclass(frozen=True)
class Release:
    """
    One release.

    Attributes:
        notes: What is new, as plain text.
        published: ISO 8601 ("": not known).
        files: Those with a size and a checksum, by name.
    """

    version: str
    notes: str = ""
    published: str = ""
    files: dict[str, File] = field(default_factory=dict)


def newest() -> Release:
    """Ask GitHub. Raises `NotReachedError` when it does not answer, `MusicctlError` when that is no release."""
    return _asked(source.newest_address())


def notes_of(version: str) -> str:
    """What was new in `version`. Raises like `newest`."""
    found = _asked(source.release_address(version))
    return found.notes if found.version == version else ""


def _asked(address: str) -> Release:
    try:
        return understood(json.loads(source.read(address, MOST_ABOUT)))
    except (ValueError, TypeError, LookupError, AttributeError, RecursionError) as exc:
        raise MusicctlError(
            f"GitHub gave an answer that is no release of musicctl. See {source.SITE}/{source.REPOSITORY}/releases"
        ) from exc


def understood(answer: Any) -> Release:
    """The release in an answer of GitHub. Raises `ValueError` and the like for a draft and all that is none."""
    version = str(answer["tag_name"]).removeprefix("v")
    if not is_version(version) or answer["draft"] is not False or answer["prerelease"] is not False:
        raise ValueError(f"no release: {version[:40]!r}")
    files = {_printable(it["name"]): found for it in answer["assets"] if (found := _file(it))}
    return Release(version, plain(str(answer.get("body") or "")), _moment(answer.get("published_at")), files)


def _file(about: dict[str, Any]) -> File | None:
    """None for a file that cannot be checked."""
    digest, size = DIGEST.fullmatch(str(about.get("digest"))), about["size"]
    return File(size, digest[1]) if digest and type(size) is int and 0 < size <= MOST_FILE else None


def _printable(name: object) -> str:
    """Raises `UnicodeEncodeError`, a `ValueError`, for half a character, which no file could keep."""
    return str(name).encode().decode()


def _moment(text: object) -> str:
    try:
        datetime.fromisoformat(_printable(text))
    except ValueError:
        return ""
    return str(text)


def plain(notes: str) -> str:
    """At most `MOST_NOTES` bytes of text that can be shown anywhere: ends of lines are its only control characters."""
    lines = notes.replace("\r\n", "\n").replace("\t", "    ")
    shown = "".join(it for it in lines if it == "\n" or unicodedata.category(it) not in ("Cc", "Cf", "Cs"))
    return shown.encode()[:MOST_NOTES].decode(errors="ignore").strip()

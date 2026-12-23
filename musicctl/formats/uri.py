"""Conversion between filesystem paths and `file://` URIs (XSPF/JSPF locations)."""

from __future__ import annotations

import os
from pathlib import PurePath
from urllib.parse import quote, unquote, urlparse


def to_uri(location: str) -> str:
    """`file://` URI for an absolute path; relative paths are percent-encoded; URLs pass through."""
    if "://" in location:
        return location
    path = PurePath(location)
    drive, rest = path.drive, location[len(path.drive) :].replace(os.sep, "/")
    encoded = quote(rest, safe="/")
    return f"file://{drive and f'/{drive}'}{encoded}" if rest.startswith("/") else encoded


def from_uri(location: str) -> str:
    """
    Filesystem path for a `file://` URI or percent-encoded relative path; other URLs pass through.

    `/C:/Music` is a path of Windows.
    """
    parsed = urlparse(location)
    if parsed.scheme == "file":
        path = unquote(parsed.path)
        return str(PurePath(path[1:])) if PurePath(path[1:]).drive else path
    if parsed.scheme:
        return location
    return unquote(location)

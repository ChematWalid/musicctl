"""Conversion between filesystem paths and `file://` URIs (XSPF/JSPF locations)."""

from __future__ import annotations

from pathlib import PurePosixPath
from urllib.parse import quote, unquote, urlparse


def to_uri(location: str) -> str:
    """`file://` URI for an absolute path; relative paths are percent-encoded; URLs pass through."""
    if "://" in location:
        return location
    encoded = quote(location, safe="/")
    return f"file://{encoded}" if PurePosixPath(location).is_absolute() else encoded


def from_uri(location: str) -> str:
    """Filesystem path for a `file://` URI or percent-encoded relative path; other URLs pass through."""
    parsed = urlparse(location)
    if parsed.scheme == "file":
        return unquote(parsed.path)
    if parsed.scheme:
        return location
    return unquote(location)

"""Numbers of versions, as musicctl gives them to its releases."""

from __future__ import annotations

import re

PATTERN = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
"""Addresses and names of files are built from a version, so it is nothing but numbers."""


def is_version(text: object) -> bool:
    """Whether `text` is like 0.5.0."""
    return isinstance(text, str) and PATTERN.fullmatch(text) is not None


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split(".")))


def is_newer(version: str, than: str) -> bool:
    """Whether `version` came after `than`."""
    return _numbers(version) > _numbers(than)

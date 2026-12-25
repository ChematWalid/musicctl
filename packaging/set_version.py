"""Writes a version into every file that has the version of musicctl, for a build of a "next" one that is only tried.

Usage: python set_version.py VERSION [FOLDER]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLACES = {
    "pyproject.toml": r'^version = "(.+)"$',
    "musicctl/__init__.py": r'^__version__ = "(.+)"$',
    "gui/Cargo.toml": r'^version = "(.+)"$',
    "gui/Cargo.lock": r'^name = "musicctl-gui"\nversion = "(.+)"$',
    "uv.lock": r'^name = "musicctl"\nversion = "(.+)"$',
}
"""Where it is in each file."""


def version_of(root: Path = ROOT) -> str:
    """The one that the package has."""
    name = "pyproject.toml"
    return _found(name, (root / name).read_bytes().decode())[1]


def set_version(version: str, root: Path = ROOT) -> None:
    """Raises `ValueError` for a file that has it nowhere, or more than once."""
    for name in PLACES:
        path = root / name
        text = path.read_bytes().decode()
        begin, end = _found(name, text).span(1)
        path.write_bytes((text[:begin] + version + text[end:]).encode())


def _found(name: str, text: str) -> re.Match[str]:
    found = list(re.finditer(PLACES[name], text, re.MULTILINE))
    if len(found) != 1:
        raise ValueError(f"{name} has the version {len(found)} times")
    return found[0]


if __name__ == "__main__":
    set_version(sys.argv[1], *map(Path, sys.argv[2:]))

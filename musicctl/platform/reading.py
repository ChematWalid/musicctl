"""Reading files that somebody may be replacing. All of musicctl reads through this or `files.read_bytes`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .files import read_bytes


def read_text(path: Path, errors: str = "strict") -> str:
    """What is in a text file (UTF-8). Raises `FileNotFoundError`, or `UnreadableError` for any other reason."""
    return read_bytes(path).decode("utf-8", errors).replace("\r\n", "\n").replace("\r", "\n")


def read_if_there(path: Path, errors: str = "strict") -> str | None:
    """The same, but None when there is no such file: to look first whether it is there would be too early."""
    if path.is_dir():
        return None
    try:
        return read_text(path, errors)
    except FileNotFoundError:
        return None


def read_json_if_there(path: Path, missing: Any) -> Any:
    """
    What is in a JSON file, or `missing` when there is no such file.

    Raises:
        ValueError: If it is damaged: no JSON, or not even UTF-8.
        UnreadableError: If it cannot be read. Then `missing` must not take its place.
    """
    text = read_if_there(path)
    return missing if text is None else json.loads(text)

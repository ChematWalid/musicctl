"""Writing and editing TOML (the standard library can only read it)."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterator
from datetime import date, datetime, time
from itertools import pairwise
from typing import Any


def dump_toml(data: dict[str, Any]) -> str:
    """TOML text for a parsed document (comments are not part of `data`)."""
    return "\n".join(_lines(data, ())).lstrip("\n") + "\n"


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007F")


def _key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else _quoted(name)


def dotted(key: tuple[str, ...]) -> str:
    """`key` as written in TOML, e.g. `smart."On Repeat".limit`."""
    return ".".join(map(_key, key))


def _inline(value: Any) -> str:
    if isinstance(value, str):
        return _quoted(value)
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, list):
        return f"[{', '.join(map(_inline, value))}]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_key(k)} = {_inline(v)}" for k, v in value.items()) + "}"
    return str(value)


def _lines(table: dict[str, Any], prefix: tuple[str, ...]) -> Iterator[str]:
    values = [f"{_key(k)} = {_inline(v)}" for k, v in table.items() if not isinstance(v, dict)]
    if prefix and (values or not table):
        yield f"\n[{dotted(prefix)}]"
    yield from values
    for k, v in table.items():
        if isinstance(v, dict):
            yield from _lines(v, (*prefix, k))


def set_key(text: str, key: tuple[str, ...], value: Any) -> str:
    """
    `text` with one setting changed (`None`: removed); comments, order and formatting stay.

    Every place that could be the right one is tried until the result means exactly what was asked
    for, so an unusual layout can only lead to an error, never to a wrong file.

    Raises:
        ValueError: If `text` has no simple place for the setting.
    """
    wanted = tomllib.loads(text)
    table: Any = wanted
    for part in key[:-1]:
        table = table.setdefault(part, {}) if isinstance(table, dict) else None
    if not isinstance(table, dict):
        raise ValueError(f"{dotted(key)} is inside a setting that is not a table")
    if value is None:
        del table[key[-1]]
    else:
        table[key[-1]] = value
    for candidate in _edits(text, key, value):
        if _meaning(candidate) == _meaning(wanted):
            return candidate
    raise ValueError(f"cannot change {dotted(key)} without rewriting the file; use `musicctl config edit`")


def _meaning(document: str | dict[str, Any]) -> str:
    """Comparable content ("" if invalid). Not `==` on tables: for Python, 1 equals true."""
    try:
        data = tomllib.loads(document) if isinstance(document, str) else document
    except tomllib.TOMLDecodeError:
        return ""
    return json.dumps(data, sort_keys=True, default=repr)


def _edits(text: str, key: tuple[str, ...], value: Any) -> Iterator[str]:
    """Candidates for `set_key`: the old setting replaced, else the new one added to its table."""
    newline = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith("\n"):
        text += newline
    lines = text.splitlines(keepends=True)

    def joined(start: int, end: int, new: str) -> str:
        return "".join(lines[:start]) + new + "".join(lines[end:])

    for start, line in enumerate(lines):
        head = re.match(r"""\s*(?:[\w.\s-]|"(?:\\.|[^"\\])*"|'[^']*')+=\s*""", line)
        if head is None or not any(name in head[0] for name in (key[-1], _key(key[-1]))):
            continue
        for end in range(start + 1, len(lines) + 1):
            old = "".join(lines[start:end])
            if _meaning(old):  # the whole value, which may span lines
                yield joined(start, end, "" if value is None else head[0] + _inline(value) + _comment(old))
                break
    if value is None:
        return
    setting = f"{_key(key[-1])} = {_inline(value)}{newline}"
    headers = [i for i, line in enumerate(lines) if re.match(r"\s*\[", line)]
    for start, end in pairwise([*headers, len(lines)]):
        while end > start + 1 and re.match(r"\s*(#|$)", lines[end - 1]):
            end -= 1  # comments at the end of a table often belong to the next one
        yield joined(end, end, setting)
        yield joined(start + 1, start + 1, setting)  # `end` may have been a line of a nested list
    if len(key) > 1:
        gap = newline if text else ""
        yield f"{text}{gap}[{dotted(key[:-1])}]{newline}{setting}"
    first = headers[0] if headers else len(lines)
    yield joined(first, first, f"{dotted(key)} = {_inline(value)}{newline}")


def _comment(setting: str) -> str:
    """The comment behind the value of `setting`, with the space before it, and the line end."""
    last = setting.rstrip("\r\n").rfind("\n") + 1
    for mark in re.finditer(r"\s*#", setting[last:]):
        if _meaning(setting[: last + mark.start()]) == _meaning(setting):
            return setting[last + mark.start() :]
    return setting[len(setting.rstrip()) :]

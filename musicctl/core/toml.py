"""Writing TOML (the standard library can only read it)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import date, datetime, time
from typing import Any


def dump_toml(data: dict[str, Any]) -> str:
    """TOML text for a parsed document (comments are not part of `data`)."""
    return "\n".join(_lines(data, ())).lstrip("\n") + "\n"


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007F")


def _key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else _quoted(name)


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
        yield f"\n[{'.'.join(map(_key, prefix))}]"
    yield from values
    for k, v in table.items():
        if isinstance(v, dict):
            yield from _lines(v, (*prefix, k))

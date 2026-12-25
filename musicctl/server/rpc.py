"""What JSON-RPC 2.0 says about requests and errors."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602


def failure(ident: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


TYPES: dict[str, type] = {"args": list, "job": int} | dict.fromkeys(
    ("pipeline", "title", "key", "value", "request"), str
)
"""Of the parameters by name; the others are true or false."""


def bad_params(method: Callable[..., Any], params: Any) -> str:
    """
    Why `params` cannot be passed to `method` ("" when they can).

    The type is compared exactly, since true is an `int` for `isinstance`.
    """
    if not isinstance(params, dict):
        return "params must be an object"
    try:
        inspect.signature(method).bind(**params)
    except TypeError:
        known = ", ".join(inspect.signature(method).parameters) or "none"
        return f"wrong or missing params (known: {known})"
    for name, value in params.items():
        expected = TYPES.get(name, bool)
        if type(value) is not expected:
            return f"{name} must be a {expected.__name__}"
    if not all(isinstance(a, str) for a in params.get("args", [])):
        return "args must be a list of strings"
    return ""

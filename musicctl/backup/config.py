"""The config file in a backup: without secrets, and merged with the one of this machine."""

from __future__ import annotations

import copy
import re
import tomllib
from collections.abc import Iterator
from typing import Any

from ..core.secrets import SECRET_KEY, SECRETS_PATH, URL_LOGIN
from ..core.toml import dump_toml

_SECRET_ASSIGNMENT = re.compile(
    r"""((?:^|[{,.#])\s*(["']?)[\w -]*(?:secret|passw|token|api[_-]?key)[\w -]*\2\s*=\s*)"""
    r"""("(?:\\.|[^"\\\n])*"|'[^'\n]*'|[^\s,}\]#"']+)""",
    re.IGNORECASE | re.MULTILINE,
)
"""`key = value`, also in comments and inline tables."""
_SECRET_OPTION = re.compile(
    r"""(--[\w-]*(?:secret|passw|token|api-?key)[\w-]*(?:=|["']\s*,\s*["']))[^"'\s]+""", re.IGNORECASE
)
"""In `extra_args`: `["--client-secret", "x"]` or `"--password=x"`."""
_PATH_KEYS = {"dir", "config", "auth_file", "mpd_playlists_dir"}
type KeyPath = tuple[str, ...]


def _leaves(table: dict[str, Any], prefix: KeyPath = ()) -> Iterator[tuple[KeyPath, Any]]:
    for key, value in table.items():
        if isinstance(value, dict):
            yield from _leaves(value, (*prefix, key))
        else:
            yield (*prefix, key), value


def _is_path(key: KeyPath) -> bool:
    """Settings that name a place on one machine."""
    return key[0] == "paths" or key[-1] in _PATH_KEYS


def _without_secrets(text: str) -> str:
    return URL_LOGIN.sub("", _SECRET_OPTION.sub(r"\1", _SECRET_ASSIGNMENT.sub(r'\1""', text)))


def scrub_config(text: str) -> tuple[str, list[str]]:
    """
    Config text with every secret value emptied (comments included), and the names of those keys.

    Raises:
        ValueError: If a secret is written in a way that could not be removed.
    """
    clean = _without_secrets(text)
    after = dict(_leaves(tomllib.loads(clean)))
    left = [".".join(k) for k, v in after.items() if SECRET_KEY.search(k[-1]) and v]
    if left:
        raise ValueError(f"cannot remove the secret {', '.join(left)}; move it to {SECRETS_PATH}")
    return clean, [".".join(k) for k, v in _leaves(tomllib.loads(text)) if after.get(k) != v]


def merge_config(
    archived: dict[str, Any], local: dict[str, Any], with_paths: bool
) -> tuple[dict[str, Any], list[str]]:
    """
    The archived config with this machine's secrets and (unless `with_paths`) its own paths.

    Returns:
        The merged table and the names of archived path settings that were not used.
    """
    merged = copy.deepcopy(archived)
    public = dict(_leaves(tomllib.loads(_without_secrets(dump_toml(local)))))
    mine = {k: v for k, v in _leaves(local) if public.get(k) != v or (_is_path(k) and not with_paths)}
    unused = []
    for key, value in _leaves(archived):
        if _is_path(key) and not with_paths and mine.get(key) != value:
            unused.append(".".join(key))
            _table(merged, key).pop(key[-1])
    for key, value in mine.items():
        _table(merged, key)[key[-1]] = value
    return merged, unused


def _table(root: dict[str, Any], key: KeyPath) -> dict[str, Any]:
    """The table holding `key`, created when missing."""
    node = root
    for part in key[:-1]:
        node = node.setdefault(part, {})
        if not isinstance(node, dict):
            raise ValueError(f"{part} is a table on one machine and a value on the other")
    return node

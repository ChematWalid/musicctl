"""The config file in a backup: without secrets, and merged with the one of this machine."""

from __future__ import annotations

import copy
import re
import tomllib
from collections.abc import Iterator
from pathlib import PureWindowsPath
from typing import Any

from ..core.fsutil import on_another_computer
from ..core.secrets import SECRET_KEY, SECRETS_PATH, URL_LOGIN
from ..core.toml import dump_toml
from ..download.plain_words import can_be_followed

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
_OF_THIS_MACHINE = {
    *("dir", "config", "auth_file", "mpd_playlists_dir"),
    *("url", "api_url", "musicbrainz_api", "coverart_api"),
    *("whisper_cli", "whisper_model", "extra_args"),
}
"""Places on it, addresses that get its keys, and what programs it runs."""
PHONE_REACH = ("phone", "reach")
_RULES = "smart"
"""Its tables have names that the user chose, and `-` before a field to sort by."""
type KeyPath = tuple[str, ...]


def _leaves(table: dict[str, Any], prefix: KeyPath = ()) -> Iterator[tuple[KeyPath, Any]]:
    for key, value in table.items():
        if isinstance(value, dict):
            yield from _leaves(value, (*prefix, key))
        else:
            yield (*prefix, key), value


def _is_of_one_machine(key: KeyPath, value: Any) -> bool:
    """
    Settings that a backup, which may be from somebody else, does not bring along by itself.

    What begins with `-` is an option for a program, whatever the setting is for, and Windows offers the login of
    the user to another computer that a path is on. Who can reach the server for the phone is decided here too.
    """
    if key[0] == _RULES:
        return False
    texts = [
        text for text in (*key, *(value if isinstance(value, list) else [value])) if isinstance(text, str)
    ]
    return (
        key[0] == "paths"
        or (key == PHONE_REACH and value == "home")
        or not _OF_THIS_MACHINE.isdisjoint(key)
        or any(text.startswith("-") or on_another_computer(PureWindowsPath(text)) for text in texts)
    )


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


def without_searches(archived: dict[str, Any], local: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """
    The archived config with only those `spotify.queries` that are links, words for the account, or here already.

    spotDL opens a file that a query names, and takes others for its options.

    Returns:
        The table and the queries that were left out.
    """
    table = archived.get("spotify")
    queries = table.get("queries") if isinstance(table, dict) else None
    if not isinstance(table, dict) or not isinstance(queries, list | dict):
        return archived, []
    here = local.get("spotify", {}).get("queries", [])
    left_out = [str(query) for query in queries if not can_be_followed(str(query)) and query not in here]
    if not left_out:
        return archived, []
    kept = [query for query in queries if str(query) not in left_out]
    return archived | {"spotify": table | {"queries": kept}}, left_out


def merge_config(
    archived: dict[str, Any], local: dict[str, Any], with_paths: bool
) -> tuple[dict[str, Any], list[str]]:
    """
    The archived config with this machine's secrets and (unless `with_paths`) what else
    is its own: places, addresses and programs.

    Returns:
        The merged table and the names of archived settings of that kind that were not used.
    """
    merged = copy.deepcopy(archived)
    public = dict(_leaves(tomllib.loads(_without_secrets(dump_toml(local)))))
    mine = {
        k: v for k, v in _leaves(local) if public.get(k) != v or (not with_paths and _is_of_one_machine(k, v))
    }
    unused = []
    for key, value in _leaves(archived):
        if not with_paths and _is_of_one_machine(key, value) and public.get(key) != value:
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

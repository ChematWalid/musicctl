"""
Secrets (API tokens, passwords) kept out of config.toml and the repo.

Lookup order: environment variable `MUSICCTL_<NAME>` (upper-case, `.`/`-` -> `_`),
then `~/.config/musicctl/secrets.toml` (`name = "value"` or nested tables).
"""

from __future__ import annotations

import logging
import os
import stat
import tomllib
from pathlib import Path
from typing import Any

from ..errors import MusicctlError

log = logging.getLogger("musicctl")

SECRETS_PATH = Path("~/.config/musicctl/secrets.toml")


def env_name(name: str) -> str:
    """Environment variable consulted for `name`."""
    return "MUSICCTL_" + name.upper().replace(".", "_").replace("-", "_")


def _load_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    mode = path.stat().st_mode
    if mode & (stat.S_IRGRP | stat.S_IROTH):
        log.warning("%s is readable by other users; run: chmod 600 %s", path, path)
    with path.open("rb") as f:
        return tomllib.load(f)


def get_secret(name: str, path: Path | None = None) -> str | None:
    """Value of secret `name` (dotted for nested tables, e.g. `subsonic.password`), or None."""
    from_env = os.environ.get(env_name(name))
    if from_env:
        return from_env
    node: Any = _load_file((path or SECRETS_PATH).expanduser())
    for part in name.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return str(node) if node not in (None, "") else None


def require_secret(name: str) -> str:
    """Like `get_secret` but raises a `MusicctlError` that says how to provide the value."""
    value = get_secret(name)
    if value is None:
        raise MusicctlError(
            f"Missing secret '{name}': set {env_name(name)} or add it to {SECRETS_PATH} (chmod 600)."
        )
    return value

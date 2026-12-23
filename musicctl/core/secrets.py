"""
Secrets (API tokens, passwords) kept out of config.toml and the repo.

Lookup order: environment variable `MUSICCTL_<NAME>` (upper-case, `.`/`-` -> `_`),
then `~/.config/musicctl/secrets.toml` (`name = "value"` or nested tables).
"""

from __future__ import annotations

import logging
import os
import re
import tomllib
from pathlib import Path
from typing import Any

from ..errors import MusicctlError
from ..platform import folders
from ..platform.files import others_can_read
from ..platform.reading import read_if_there

log = logging.getLogger("musicctl")

SECRETS_PATH = Path(folders.CONFIG, "secrets.toml")
SECRET_KEY = re.compile(r"secret|passw|token|api[_-]?key", re.IGNORECASE)
URL_LOGIN = re.compile(r"""(?<=://)[^/\s"'@]*:[^/\s"'@]*@""")
HIDDEN = "***"


def redact(value: Any, key: str = "") -> Any:
    """
    A setting (or table, or list of program options) with every secret in it replaced by `HIDDEN`.

    In a list, `--client-secret` hides what follows; in a text, `--password=X` hides X.
    """
    if isinstance(value, dict):
        return {k: redact(v, k) for k, v in value.items()}
    if SECRET_KEY.search(key) and value:
        return HIDDEN
    if isinstance(value, list):
        options = [v if isinstance(v, str) and v.startswith("--") and "=" not in v else "" for v in value]
        return [redact(v, option) for option, v in zip(["", *options], value, strict=False)]
    if isinstance(value, str):
        option, equals, _rest = value.partition("=")
        if equals and option.startswith("--") and SECRET_KEY.search(option):
            return f"{option}={HIDDEN}"
        return URL_LOGIN.sub(f"{HIDDEN}@", value)
    return value


def env_name(name: str) -> str:
    """Environment variable consulted for `name`."""
    return "MUSICCTL_" + name.upper().replace(".", "_").replace("-", "_")


def _load_file(path: Path) -> dict[str, Any]:
    if (text := read_if_there(path)) is None:
        return {}
    if others_can_read(path):
        log.warning("%s is readable by other users; run: chmod 600 %s", path, path)
    return tomllib.loads(text)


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

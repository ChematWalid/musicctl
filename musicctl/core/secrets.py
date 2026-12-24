"""
Secrets (API tokens, passwords) kept out of config.toml and the repo.

`SECRETS` are all that musicctl asks for. Lookup order: environment variable `MUSICCTL_<NAME>` (upper-case, `.`/`-` -> `_`),
then `~/.config/musicctl/secrets.toml` (`name = "value"` or nested tables).
"""

from __future__ import annotations

import logging
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..actions import Action
from ..errors import DamagedSecretsError, MusicctlError
from ..platform import folders
from ..platform.files import others_can_read
from ..platform.reading import read_if_there
from .config import MARK

log = logging.getLogger("musicctl")

SECRETS_PATH = Path(folders.CONFIG, "secrets.toml")
SECRET_KEY = re.compile(r"secret|passw|token|api[_-]?key", re.IGNORECASE)
URL_LOGIN = re.compile(r"""(?<=://)[^/\s"'@]*:[^/\s"'@]*@""")
HIDDEN = "***"
NO_TOML = "="
"""Stands for a file that is not even text, so that it counts as damaged."""
LASTFM_PAGE = "https://www.last.fm/api/account/create"


@dataclass(frozen=True)
class Secret:
    """
    A key or password that musicctl can use.

    Attributes:
        page: Where to get it.
        action: What comes next once it is set.
        in_config: Whether it also counts when it stands in config.toml, as it did once.
    """

    label: str
    help: str
    page: str = ""
    action: Action = ""
    in_config: bool = False


SECRETS = {
    "listenbrainz.token": Secret(
        "ListenBrainz token", "To send what you play.", "https://listenbrainz.org/settings/"
    ),
    "lastfm.api_key": Secret(
        "Last.fm API key", "You get it together with the API secret.", LASTFM_PAGE, "login_lastfm"
    ),
    "lastfm.api_secret": Secret(
        "Last.fm API secret", "You get it together with the API key.", LASTFM_PAGE, "login_lastfm"
    ),
    "spotify.client_secret": Secret(
        "Secret of your own Spotify app",
        "Only if you use an app of your own. Its id is a setting.",
        "https://developer.spotify.com/dashboard",
        in_config=True,
    ),
    "subsonic.password": Secret("Subsonic password", "The password of your user on your server."),
    "jellyfin.token": Secret("Jellyfin API key", "Your server makes one: Dashboard, API Keys."),
}
"""All that the code asks for, by the name in secrets.toml."""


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
    try:
        text = read_if_there(path)
    except UnicodeDecodeError:
        text = NO_TOML
    if text is None:
        return {}
    if others_can_read(path):
        log.warning("%s is readable by other users; run: chmod 600 %s", path, path)
    try:
        return tomllib.loads(text.removeprefix(MARK))
    except tomllib.TOMLDecodeError:
        damaged = f"{path} is damaged: it is no valid TOML."
    raise DamagedSecretsError(damaged, path.parent)


def get_secret(name: str, path: Path | None = None) -> str | None:
    """Value of secret `name` (dotted for nested tables, e.g. `subsonic.password`), or None."""
    return os.environ.get(env_name(name)) or saved_secret(name, path)


def saved_secret(name: str, path: Path | None = None) -> str | None:
    """The one in the file, whatever the environment has."""
    node: Any = _load_file((path or SECRETS_PATH).expanduser())
    for part in name.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return str(node) if node not in (None, "") else None


def require_secret(name: str) -> str:
    """Like `get_secret` but raises a `MusicctlError` when there is none."""
    value = get_secret(name)
    if value is None:
        label = SECRETS[name].label if name in SECRETS else name
        raise MusicctlError(f"{label}: not set.", action="set_secret")
    return value

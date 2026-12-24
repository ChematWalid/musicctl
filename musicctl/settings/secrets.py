"""The keys and passwords of services: whether each is set, and changing one. No value ever leaves this module."""

from __future__ import annotations

import os
import tomllib
import unicodedata
from contextlib import suppress
from pathlib import Path
from typing import Any

from ..core import secrets
from ..core.config import MARK, MusicConfig
from ..core.lock import library_lock
from ..core.secrets import SECRETS, env_name, saved_secret
from ..core.toml import set_key
from ..errors import DamagedSecretsError, MusicctlError, UnusableFileError, UsageError
from ..platform.files import read_bytes
from ..platform.writing import atomic_write_bytes

LOCK_FILENAME = "secrets.lock"
LOCK_SECONDS = 10.0
MAX_CHARACTERS = 10_000
UNFIT = ("Cc", "Cs", "Zl", "Zp")
"""Unicode categories of what no key has: control characters, halves of characters, ends of lines."""


def _in_config(key: str, cfg: MusicConfig) -> bool:
    table, _, name = key.partition(".")
    return SECRETS[key].in_config and bool(cfg.section(table).get(name))


def _in_file(key: str) -> tuple[bool, str]:
    """Whether secrets.toml has one, and why that cannot be known ("" when it can)."""
    try:
        return saved_secret(key) is not None, ""
    except MusicctlError as exc:
        return False, str(exc)


def _note(variable: str, origin: str, in_file: bool) -> str:
    """What to say when the one that counts is not the one in the file."""
    if origin == "environment" and in_file:
        return f"{variable} is set in the environment, and counts before the one that is saved here."
    if origin == "environment":
        return f"It comes from {variable} in the environment, which musicctl cannot change."
    return "It stands in config.toml. This is the safer place for it." if origin == "config" else ""


def _origin(key: str, cfg: MusicConfig, in_file: bool) -> str:
    """Where the one that counts comes from."""
    if os.environ.get(env_name(key)):
        return "environment"
    if in_file:
        return "file"
    return "config" if _in_config(key, cfg) else ""


def state(key: str, cfg: MusicConfig) -> dict[str, Any]:
    """One of `SECRETS` as JSON, without its value; docs/GUIDE.md describes it."""
    secret, variable = SECRETS[key], env_name(key)
    in_file, problem = _in_file(key)
    origin = _origin(key, cfg, in_file)
    return {
        "key": key,
        "label": secret.label,
        "help": secret.help,
        "page": secret.page,
        "action": secret.action,
        "set": None if problem and origin != "environment" else bool(origin),
        "origin": "" if problem and origin != "environment" else origin,
        "in_file": in_file,
        "variable": variable,
        "note": problem or _note(variable, origin, in_file),
    }


def states(cfg: MusicConfig) -> list[dict[str, Any]]:
    """All of them."""
    return [state(key, cfg) for key in SECRETS]


def known(key: str) -> str:
    """`key` if it is one of `SECRETS`. The error does not repeat it: it may be the value, in the wrong place."""
    if key not in SECRETS:
        raise UsageError(f"musicctl has no such key or password. It knows: {', '.join(SECRETS)}.")
    return key


def cleaned(value: str) -> str:
    """`value` without the end of its line. Raises `UsageError`, which tells nothing of it, if it cannot be one."""
    value = value.removeprefix("\ufeff").removesuffix("\n").removesuffix("\r")
    if not value.strip():
        raise UsageError("No value was given. Nothing was changed.")
    if len(value) > MAX_CHARACTERS or any(unicodedata.category(c) in UNFIT for c in value):
        raise UsageError(
            "This cannot be a key or password: it must be one line of text. Nothing was changed."
        )
    return value


def change(
    cfg: MusicConfig, key: str, value: str | None, dry_run: bool = False, timeout: float = LOCK_SECONDS
) -> dict[str, Any]:
    """
    Save `value` for `key` in secrets.toml, or remove it (None); the rest of the file stays. Returns its `state`.

    Raises:
        UsageError: For an unknown key, or a value that cannot be one.
        MusicctlError: If the file cannot be read, changed or written.
    """
    known(key)
    save(cfg, key, None if value is None else cleaned(value), dry_run, timeout)
    return state(key, cfg)


def save(
    cfg: MusicConfig, key: str, value: str | None, dry_run: bool = False, timeout: float = LOCK_SECONDS
) -> None:
    """The same for a key that musicctl itself has made a value for. Raises `MusicctlError`."""
    path = Path(secrets.SECRETS_PATH).expanduser().resolve()
    with library_lock(cfg.state_dir, timeout=timeout, filename=LOCK_FILENAME):
        if value is None and saved_secret(key) is None:
            return
        text = _changed(path, key, value)
        if not dry_run:
            _write(path, text)


def _changed(path: Path, key: str, value: str | None) -> bytes:
    """
    The new content of the file.

    The errors on the way are not chained to the one that is raised: they can carry the content of the file.
    """
    try:
        old = read_bytes(path).decode().removeprefix(MARK)
        tomllib.loads(old)
    except FileNotFoundError:
        old = ""
    except ValueError:
        old = None
    if old is not None:
        with suppress(ValueError):
            return set_key(old, tuple(key.split(".")), value).encode()
    raise DamagedSecretsError(
        f"{path} is damaged, or written in a way that musicctl cannot change. It is as it was.", path.parent
    )


def _write(path: Path, data: bytes) -> None:
    try:
        atomic_write_bytes(path, data, 0o600, lasting=True)
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
    else:
        return
    raise UnusableFileError(f"{path} cannot be written: {reason}.", path.parent)

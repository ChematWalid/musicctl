"""Reading what `musicctl config set` was given."""

from __future__ import annotations

import tomllib
from typing import Any

from ..core.config import MusicConfig
from ..core.secrets import redact
from ..core.toml import dotted
from ..errors import UsageError
from ..registry import nearest
from .base import KINDS
from .table import find, groups

FORMER_NAMES_THAT_STILL_WORK = ("tagging.auto_lyrics",)

WORDS = ("true", "false", "yes", "no", "on", "off")


def _is_table(name: str) -> bool:
    return any(s.key.startswith(f"{name}.") for settings in groups().values() for s in settings)


def _refuse_misspelled(name: str) -> None:
    keys = [s.key for settings in groups().values() for s in settings]
    table = name.rpartition(".")[0]
    first, _, rest = name.partition(".")
    alike = [key for key in keys if key.partition(".")[2] == rest and nearest(first, [key.partition(".")[0]])]
    if (
        first != "smart"
        and name not in FORMER_NAMES_THAT_STILL_WORK
        and (not table or alike or any(key.rpartition(".")[0] == table for key in keys))
    ):
        raise UsageError(f"Unknown setting: {name}{nearest(name, alike or keys)}")


def _from_text(text: str) -> Any:
    try:
        document = tomllib.loads(f"value = {text}")
    except tomllib.TOMLDecodeError:
        return text
    return document["value"] if len(document) == 1 else text


def parse_value(key: tuple[str, ...], text: str, old: Any, cfg: MusicConfig) -> Any:
    """
    `text` as TOML, else as plain text, for the setting `key`.

    One that the table of settings does not have, as of a plugin, must have the type of its present value `old`.
    Rules of smart playlists are checked completely afterwards.

    `bool` takes any text as true, so the words count. A number may stand for a text, as in `bitrate = 320`.

    Raises:
        UsageError: If it cannot be a value of this setting; the message says what can.
    """
    name, setting = dotted(key), find(".".join(key))
    if setting is None and _is_table(name):
        raise UsageError(f"{name} must be set key by key: it is a table")
    if setting is None:
        _refuse_misspelled(name)
    wanted = (
        KINDS[setting.kind][0] if setting else type(old) if old is not None and key[0] != "smart" else None
    )
    value = _from_text(text)
    if redact(value) != value:
        raise UsageError(f"{name}: the value contains a secret, which does not belong in config.toml.")
    if isinstance(value, str) and wanted is not str and text.lower() in WORDS:
        raise UsageError(f"{name}: write true or false, or '\"{value}\"' for the text")
    if wanted is str and not isinstance(value, str | bool):
        value = text
    items = value if isinstance(value, list) else [value]
    if not all(isinstance(item, str | bool | int | float) for item in items):
        raise UsageError(f"{name}: only text, numbers, true/false and lists of them can be set")
    if setting:
        return setting.check(value, cfg)
    if wanted is not None and type(value) is not wanted:
        kinds = dict(KINDS.values())
        raise UsageError(f"{name} must be {kinds.get(wanted, 'set key by key: it is a table')}")
    return value


def danger_of(key: tuple[str, ...], text: str, cfg: MusicConfig) -> str:
    """What to confirm before `text` is set ("" when there is nothing, or when it is set already)."""
    setting = find(".".join(key))
    if setting is None or setting.kind != "choice" or setting.choices is None:
        return ""
    chosen = next((c for c in setting.choices(cfg) if c.value.casefold() == text.casefold()), None)
    now = cfg.section(".".join(key[:-1])).get(key[-1])
    return chosen.danger if chosen and chosen.value != now else ""

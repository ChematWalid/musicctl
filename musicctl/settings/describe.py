"""The settings with what they are now, as `musicctl config options` gives them."""

from __future__ import annotations

import copy
import os
from dataclasses import asdict
from typing import Any

from ..actions import ACTIONS
from ..core.config import MusicConfig, config_from_dict
from ..core.secrets import env_name, get_secret, redact
from ..formats import FORMATS
from . import choices
from .base import Choice, Setting
from .table import groups

SECRETS = {
    "listenbrainz.token": "ListenBrainz token",
    "lastfm.api_key": "Last.fm API key",
    "lastfm.api_secret": "Last.fm API secret",
    "spotify.client_secret": "Secret of your own Spotify app",
    "subsonic.password": "Subsonic password",
    "jellyfin.token": "Jellyfin API key",
}
"""What is asked for with `core.secrets`, and what it is called."""


def _stored(data: dict[str, Any], key: str) -> Any:
    node: Any = data
    for part in key.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def _default(setting: Setting, cfg: MusicConfig) -> Any:
    """What holds when `setting` is not set; for some that depends on the other settings."""
    if not callable(setting.default):
        return setting.default
    data = copy.deepcopy(cfg.raw)
    table, _, name = setting.key.rpartition(".")
    node = _stored(data, table)
    if isinstance(node, dict):
        node.pop(name, None)
    return setting.default(config_from_dict(data))


def _choices(setting: Setting, value: Any, cfg: MusicConfig) -> list[Choice]:
    """The choices, and what is set without being one."""
    if setting.choices is None:
        return []
    found = setting.choices(cfg)
    known = {choice.value for choice in found}
    present = value if isinstance(value, list) else [value]
    odd = [str(item) for item in present if item is not None and str(item) not in known]
    problem = "" if setting.others else "musicctl does not know it"
    return found + [Choice(item, item, not problem, why=problem) for item in dict.fromkeys(odd)]


def describe(setting: Setting, group: str, cfg: MusicConfig) -> dict[str, Any]:
    """One setting as JSON."""
    stored, default = _stored(cfg.raw, setting.key), _default(setting, cfg)
    value = default if stored is None else redact(stored)
    if setting.kind == "choice" and isinstance(value, str):  # a known name may be written in capitals
        spelled = {c.value.casefold(): c.value for c in setting.choices(cfg)} if setting.choices else {}
        value = spelled.get(value.casefold(), value)
    texts = {name: getattr(setting, name) for name in ("label", "help", "danger", "example", "path")}
    return {
        "key": setting.key,
        "type": setting.kind,
        "group": group,
        "advanced": setting.advanced,
        **texts,
        "action": setting.action(cfg) if callable(setting.action) else setting.action,
        "default": default,
        "value": value,
        "origin": "default" if stored is None else "config",
        "min": setting.min,
        "max": setting.max,
        "others": setting.others,
        "choices": [asdict(choice) for choice in _choices(setting, value, cfg)],
        "needs": asdict(setting.needs) if setting.needs else None,
    }


def _secret(name: str, label: str, cfg: MusicConfig) -> dict[str, Any]:
    if os.environ.get(env_name(name)):
        origin = "environment"
    elif get_secret(name) is not None:
        origin = "file"
    else:
        origin = "config" if _stored(cfg.raw, name) else ""
    return {"key": name, "label": label, "set": bool(origin), "origin": origin}


def _playlist_files(cfg: MusicConfig) -> list[dict[str, Any]]:
    ends = {name: [end.lstrip(".") for end in found.extensions] for name, found in FORMATS.items()}
    return [asdict(choice) | {"extensions": ends[choice.value]} for choice in choices.playlist_formats(cfg)]


def options(cfg: MusicConfig) -> dict[str, Any]:
    """All settings, the secrets without their values, and the choices of commands that are no settings."""
    return {
        "settings": [describe(s, group, cfg) for group, settings in groups().items() for s in settings],
        "secrets": [_secret(name, label, cfg) for name, label in SECRETS.items()],
        "lists": {
            "push_privacy": [asdict(choice) for choice in choices.privacy(cfg)],
            "playlist_files": _playlist_files(cfg),
        },
    }


def as_text(found: dict[str, Any]) -> str:
    """The settings for people: what each is, and what it can be."""
    lines, group = [], ""
    for it in found["settings"]:
        if it["group"] != group:
            group = it["group"]
            lines += ["", group]
        value = "not set" if it["value"] in (None, "", []) else _shown(it["value"])
        lines.append(f"  {it['key']} = {value}{'' if it['origin'] == 'config' else ' (default)'}")
        lines.append(f"      {it['label']}. {it['help']}".rstrip())
        if it["action"]:
            lines.append(f"      {ACTIONS[it['action']]}")
        names = [c["value"] + (f" ({c['why']})" if c["why"] else "") for c in it["choices"] if c["value"]]
        if names:
            lines.append(f"      Can be: {', '.join(names)}{', or another name' if it['others'] else ''}")
        elif it["max"] is not None:
            lines.append(f"      From {it['min']} to {it['max']}")
    lines += ["", "Secrets (never in config.toml)"]
    lines += [f"  {it['key']}: {it['origin'] or 'not set'}" for it in found["secrets"]]
    return "\n".join(lines).lstrip()


def _shown(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(map(str, value))
    return str(value).lower() if isinstance(value, bool) else str(value)

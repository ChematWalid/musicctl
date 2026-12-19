"""`musicctl config`: locate, show, create, change or migrate the configuration."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tomllib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..app import open_app
from ..core.config import (
    DEFAULT_CONFIG_PATH,
    LEGACY_CONFIG_PATH,
    MusicConfig,
    config_from_dict,
    existing_config_path,
    resolve_config_path,
)
from ..core.fsutil import atomic_write_text
from ..core.lock import library_lock
from ..core.secrets import SECRET_KEY, SECRETS_PATH, env_name, redact
from ..core.toml import dotted, set_key
from ..errors import MusicctlError, UsageError
from ..smart.refresh import configured_rules
from .base import CommandSpec, Context, register

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `config`."""
    p.add_argument(
        "action",
        choices=["path", "show", "set", "unset", "init", "edit", "migrate"],
        nargs="?",
        default="path",
    )
    p.add_argument("key", nargs="?", help="set, unset: dotted name, e.g. sync.link_mode")
    p.add_argument("value", nargs="?", help="set: a TOML value, or plain text")


def _path(ctx: Context) -> Path:
    return resolve_config_path(ctx.args.config)


def _parse_key(text: str) -> tuple[str, ...]:
    """`a.b` or `smart."On Repeat".limit` as its parts."""
    try:
        node: Any = tomllib.loads(f"{text} = 0")
    except tomllib.TOMLDecodeError:
        node = {}
    parts = []
    while isinstance(node, dict) and len(node) == 1:
        [(part, node)] = node.items()
        parts.append(part)
    if node != 0:
        raise UsageError(
            f"Not a setting name: {text!r} (quote parts with spaces: 'smart.\"On Repeat\".limit')"
        )
    return tuple(parts)


def _find(table: Any, key: tuple[str, ...]) -> Any:
    for part in key:
        table = table.get(part) if isinstance(table, dict) else None
    return table


def _parse_value(key: tuple[str, ...], text: str, old: Any) -> Any:
    """`text` as TOML, else as plain text; its type must be that of the example config or of `old`."""
    name = dotted(key)
    # Optional settings are commented out in the example.
    example = re.sub(r"^# (?=\w+ = )", "", EXAMPLE.read_text(encoding="utf-8"), flags=re.MULTILINE)
    known = _find(tomllib.loads(example), key)
    known = old if known is None else known
    if key[0] == "smart":
        known = None  # rules are checked completely afterwards
    try:
        document = tomllib.loads(f"value = {text}")
        value = document["value"] if len(document) == 1 else text
    except tomllib.TOMLDecodeError:
        value = text
    if redact(value) != value:
        raise UsageError(f"{name}: the value contains a secret, which does not belong in config.toml.")
    words = ("true", "false", "yes", "no", "on", "off")
    if isinstance(value, str) and not isinstance(known, str) and text.lower() in words:
        raise UsageError(f"{name}: write true or false, or '\"{value}\"' for the text")  # any text is true
    if isinstance(known, str) and not isinstance(value, str | bool):
        value = text  # bitrate = 320
    items = value if isinstance(value, list) else [value]
    if not all(isinstance(item, str | bool | int | float) for item in items):
        raise UsageError(f"{name}: only text, numbers, true/false and lists of them can be set")
    if known is not None and type(value) is not type(known):
        kinds = {bool: "true or false", str: "text", int: "a whole number", list: 'a list like ["a"]'}
        raise UsageError(f"{name} must be {kinds.get(type(known), 'set key by key: it is a table')}")
    return value


def rewrite_config(ctx: Context, change: Callable[[str], str]) -> MusicConfig:
    """
    Replace the text of the config file with `change(text)` and return the new config.

    Nothing is written in a dry run, or when the result does not load. A symlink and the file's mode stay.
    """
    path = existing_config_path(ctx.args.config)
    with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout, filename="config.lock"):
        new = change(path.read_bytes().decode() if path.is_file() else "")
        cfg = config_from_dict(tomllib.loads(new))
        open_app(cfg)
        if not ctx.dry_run:
            target = path.resolve()  # a symlinked config stays a symlink
            try:
                mode = target.stat().st_mode & 0o7777 if target.is_file() else None
                atomic_write_text(target, new, mode)
            except OSError as exc:
                raise MusicctlError(f"Cannot write {target}: {exc}") from exc
    return replace(cfg, path=path)


def _change(ctx: Context, path: Path) -> int:
    """`config set KEY VALUE` and `config unset KEY`."""
    args = ctx.args
    if args.key is None or (args.value is None) == (args.action == "set"):
        raise UsageError("Use `config set KEY VALUE` or `config unset KEY`.")
    key = _parse_key(args.key)
    name = dotted(key)
    if SECRET_KEY.search(key[-1]):
        secret = name.removeprefix("sinks.")
        raise UsageError(
            f"{name} is a secret and does not belong in config.toml: "
            f"put it in {SECRETS_PATH} as {secret}, or in {env_name(secret)}."
        )
    value = None

    def edit(text: str) -> str:
        nonlocal value
        old = _find(tomllib.loads(text), key)
        if args.action == "set":
            value = _parse_value(key, args.value, old)
        elif old is None:
            raise UsageError(f"{name} is not set in {path}.")
        elif isinstance(old, dict):
            raise UsageError(f"{name} is a table; unset its settings one by one.")
        new = set_key(text, key, value)
        if key[0] == "smart":
            configured_rules(config_from_dict(tomllib.loads(new)))
        return new

    rewrite_config(ctx, edit)
    data = {"path": str(path), "key": name}
    if value is None:
        ctx.out.emit(data, f"{name} removed from {path}")
    else:
        ctx.out.emit({**data, "value": value}, f"{name} = {json.dumps(value, ensure_ascii=False)} in {path}")
    return 0


def run(ctx: Context) -> int:
    """Execute `config`."""
    action, path = ctx.args.action, _path(ctx)
    if action in ("set", "unset"):
        return _change(ctx, path)
    if ctx.args.key is not None:
        raise UsageError(f"`config {action}` takes no further arguments.")
    if action == "path":
        ctx.out.emit(
            {"path": str(path), "exists": path.is_file(), "state_dir": str(ctx.cfg.state_dir)},
            f"{path}{'' if path.is_file() else ' (missing: defaults apply)'}",
        )
    elif action == "show":
        existing_config_path(ctx.args.config)
        shown = redact(ctx.cfg.raw)
        ctx.out.emit(shown, json.dumps(shown, indent=2, ensure_ascii=False, default=str))
    elif action == "init":
        if path.exists():
            raise UsageError(f"{path} already exists; not overwriting.")
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(EXAMPLE, path)
        ctx.out.emit(
            {"path": str(path)}, f"Created {path} from the example; edit it with `musicctl config edit`."
        )
    elif action == "edit":
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "nano"
        return subprocess.run([editor, str(path)], check=False).returncode
    else:
        if DEFAULT_CONFIG_PATH.exists():
            raise UsageError(f"{DEFAULT_CONFIG_PATH} already exists.")
        if not LEGACY_CONFIG_PATH.is_file():
            raise UsageError(f"No legacy config at {LEGACY_CONFIG_PATH}.")
        DEFAULT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LEGACY_CONFIG_PATH, DEFAULT_CONFIG_PATH)
        ctx.out.emit(
            {"path": str(DEFAULT_CONFIG_PATH)},
            f"Copied {LEGACY_CONFIG_PATH} -> {DEFAULT_CONFIG_PATH} (the old file is kept).",
        )
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run."""
    texts = {
        "set": f"Change the setting {args.key}",
        "unset": f"Remove the setting {args.key}",
        "init": "Create the configuration",
        "edit": "Edit the configuration",
        "migrate": "Copy the old configuration",
    }
    return texts.get(args.action, "")


def secrets(args: argparse.Namespace) -> list[str]:
    """What the activity log must not contain: somebody may try to set a password here."""
    found = SECRET_KEY.search(f"{args.key} {args.value}")
    return [args.value or "", (args.key or "").partition("=")[2]] if found else []


COMMAND = register(
    CommandSpec(
        "config",
        "Show, create, change or migrate the configuration",
        configure,
        run,
        mutates=False,
        interactive=("edit",),
        needs_config=False,
        title=title,
        secrets=secrets,
    )
)

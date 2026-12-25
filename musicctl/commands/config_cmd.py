"""`musicctl config`: locate, show, create, change or migrate the configuration."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..core.config import (
    DEFAULT_CONFIG_PATH,
    LEGACY_CONFIG_PATH,
    MusicConfig,
    config_from_dict,
    existing_config_path,
    load_config,
    resolve_config_path,
)
from ..core.secrets import SECRET_KEY, redact
from ..core.toml import dotted, set_key
from ..errors import MusicctlError, UsageError
from ..ops.config_file import restore, rewrite
from ..platform import folders
from ..platform.programs import EDITOR, find_program
from ..platform.reading import read_text
from ..settings.change import danger_of, parse_value
from ..settings.describe import as_text, options
from ..settings.search import narrowed
from ..smart.rules import rules_from_config
from ..ui.prompt import confirm
from ..updates import mode as updates
from . import config_secret
from .base import CommandSpec, Context, register

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"

EXAMPLE_FOLDERS = {
    "~/Music/musicctl/Tracks": folders.TRACKS,
    "~/Music/musicctl/Playlists": folders.PLAYLISTS,
    "~/.local/state/musicctl": folders.STATE,
    "~/.config/musicctl": folders.CONFIG,
}
"""What stands in the example, and what it is on this computer."""


def example_text() -> str:
    """The example config with the folders of this computer."""
    text = read_text(EXAMPLE)
    for written, here in EXAMPLE_FOLDERS.items():
        text = text.replace(written, here)
    return text


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `config`."""
    p.add_argument(
        "action",
        choices=["path", "show", "options", "set", "unset", "secret", "init", "edit", "restore", "migrate"],
        nargs="?",
        default="path",
    )
    p.add_argument(
        "key",
        nargs="?",
        help="set, unset, secret: dotted name, e.g. sync.link_mode; options: a word to look for",
    )
    p.add_argument("value", nargs="?", help="set: a TOML value, or plain text; options: one more word")
    p.add_argument("more", nargs="*", help="options: more words")
    p.add_argument("--clear", action="store_true", help="secret: remove it from secrets.toml")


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
    if node != 0 and SECRET_KEY.search(text):
        raise UsageError("Not a setting name.")
    if node != 0:
        raise UsageError(
            f"Not a setting name: {text!r} (quote parts with spaces: 'smart.\"On Repeat\".limit')"
        )
    return tuple(parts)


def _find(table: Any, key: tuple[str, ...]) -> Any:
    for part in key:
        table = table.get(part) if isinstance(table, dict) else None
    return table


def rewrite_config(ctx: Context, change: Callable[[str], str]) -> MusicConfig:
    """Change the text of the config file that is used, see `ops.config_file.rewrite`."""
    path = existing_config_path(ctx.args.config)
    return rewrite(ctx.cfg, path, change, ctx.dry_run, ctx.args.lock_timeout)


FOLLOWS: dict[str, tuple[Callable[[MusicConfig, Any], None], Any]] = {
    updates.SETTING: (updates.follow, updates.ASK)
}
"""What the system has to do as a setting says, with the default. Where it refuses, the setting stays as it was."""


def _change(ctx: Context, path: Path) -> int:
    """`config set KEY VALUE` and `config unset KEY`."""
    args = ctx.args
    if args.key is None or (args.value is None) == (args.action == "set"):
        raise UsageError("Use `config set KEY VALUE` or `config unset KEY`.")
    key = _parse_key(args.key)
    name = dotted(key)
    if SECRET_KEY.search(key[-1]):
        raise UsageError(f"{name} is a secret and does not belong in config.toml.", action="set_secret")
    danger = danger_of(key, args.value, ctx.cfg) if args.action == "set" else ""
    if not (ctx.out.json_mode or ctx.dry_run):
        confirm(danger)
    value = None

    def edit(text: str) -> str:
        nonlocal value
        old = _find(tomllib.loads(text), key)
        if args.action == "set":
            value = parse_value(key, args.value, old, ctx.cfg)
        elif old is None:
            raise UsageError(f"{name} is not set in {path}.")
        elif isinstance(old, dict):
            raise UsageError(f"{name} is a table; unset its settings one by one.")
        new = set_key(text, key, value)
        if key[0] == "smart":
            rules_from_config(config_from_dict(tomllib.loads(new)).section("smart"))
        if name in FOLLOWS and not ctx.dry_run:
            follow, default = FOLLOWS[name]
            follow(ctx.cfg, default if value is None else value)
        return new

    rewrite_config(ctx, edit)
    data = {"path": str(path), "key": name}
    if value is None:
        ctx.out.emit(data, f"{name} removed from {path}")
    else:
        ctx.out.emit({**data, "value": value}, f"{name} = {json.dumps(value, ensure_ascii=False)} in {path}")
    return 0


def _migrate(ctx: Context) -> None:
    """Copy the config of the former `spotify-sync`."""
    if DEFAULT_CONFIG_PATH.exists():
        raise UsageError(f"{DEFAULT_CONFIG_PATH} already exists.")
    if not LEGACY_CONFIG_PATH.is_file():
        raise UsageError(f"No legacy config at {LEGACY_CONFIG_PATH}.")
    if not ctx.dry_run:
        DEFAULT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LEGACY_CONFIG_PATH, DEFAULT_CONFIG_PATH)
    ctx.out.emit(
        {"path": str(DEFAULT_CONFIG_PATH)},
        f"Copied {LEGACY_CONFIG_PATH} -> {DEFAULT_CONFIG_PATH} (the old file is kept).",
    )


def _restore(ctx: Context, path: Path) -> None:
    """Go back to the last settings that could be read."""
    aside = restore(path, ctx.dry_run)
    ctx.out.emit(
        {"path": str(path), "broken": str(aside)},
        f"{path} is again as it was when it could last be read. The broken file is kept as {aside.name}.",
    )


def _editor() -> list[str]:
    """The editor with its options. A path may have spaces, so it is looked for as a whole first."""
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or EDITOR
    if program := find_program(editor):
        return [program]
    words = shlex.shlex(editor, posix=True)
    words.whitespace_split, words.commenters, words.escape = True, "", ""
    name, *options = [*words] or [editor]
    if not (program := find_program(name)):
        raise MusicctlError(f"The editor {editor} is not there. Name another one in the variable EDITOR.")
    return [program, *options]


def _edit(ctx: Context, path: Path) -> int:
    if ctx.dry_run:
        raise UsageError("An editor changes the file itself, so this cannot be tried. Nothing was changed.")
    editor = _editor()
    path.parent.mkdir(parents=True, exist_ok=True)
    return subprocess.run([*editor, str(path)], check=False).returncode


def _init(ctx: Context, path: Path) -> None:
    """Also makes the folders that the example names: later they are only missing when their disk is."""
    if path.exists():
        raise UsageError(f"{path} already exists; not overwriting.")
    if not ctx.dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(example_text(), encoding="utf-8")
        written = load_config(path)
        for folder in (written.tracks_dir, written.playlists_dir):
            folder.mkdir(parents=True, exist_ok=True)
    ctx.out.emit(
        {"path": str(path)}, f"Created {path} from the example; edit it with `musicctl config edit`."
    )


def run(ctx: Context) -> int:
    """Execute `config`."""
    action, path = ctx.args.action, _path(ctx)
    if ctx.args.more and action != "options":
        raise UsageError(f"`config {action}` takes fewer arguments. Put a value with spaces in quotes.")
    if action == "secret":
        return config_secret.run(ctx)
    if ctx.args.clear:
        raise UsageError("--clear goes with `config secret KEY`.")
    if action in ("set", "unset"):
        return _change(ctx, path)
    if ctx.args.key is not None and action != "options":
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
    elif action == "options":
        existing_config_path(ctx.args.config)
        wanted = " ".join(filter(None, (ctx.args.key, ctx.args.value, *ctx.args.more)))
        found = narrowed(options(ctx.cfg), wanted) if wanted else options(ctx.cfg)
        ctx.out.emit(found, as_text(found) or f"No setting is found by: {wanted}")
    elif action == "init":
        _init(ctx, path)
    elif action == "restore":
        _restore(ctx, path)
    elif action == "edit":
        return _edit(ctx, path)
    else:
        _migrate(ctx)
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run."""
    texts = {
        "set": f"Change the setting {args.key}",
        "unset": f"Remove the setting {args.key}",
        "init": "Create the configuration",
        "edit": "Edit the configuration",
        "restore": "Go back to the last settings that could be read",
        "migrate": "Copy the old configuration",
    }
    return texts.get(args.action, "")


def secrets(args: argparse.Namespace) -> list[str]:
    """What the activity log must not contain: somebody may try to set a password here."""
    found = SECRET_KEY.search(" ".join([args.key or "", args.value or "", *args.more]))
    return [args.value or "", (args.key or "").partition("=")[2], *args.more] if found else []


COMMAND = register(
    CommandSpec(
        "config",
        "Show, create, change or migrate the configuration",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        interactive=("edit", "secret"),
        needs_config=False,
        without_settings=("path", "edit", "restore"),
        title=title,
        secrets=secrets,
    )
)

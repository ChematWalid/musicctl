"""`musicctl config`: locate, show, create, edit or migrate the configuration."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from ..core.config import DEFAULT_CONFIG_PATH, LEGACY_CONFIG_PATH, existing_config_path, resolve_config_path
from ..errors import UsageError
from .base import CommandSpec, Context, register

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `config`."""
    p.add_argument("action", choices=["path", "show", "init", "edit", "migrate"], nargs="?", default="path")


def _path(ctx: Context) -> Path:
    return resolve_config_path(ctx.args.config)


def run(ctx: Context) -> int:
    """Execute `config`."""
    action, path = ctx.args.action, _path(ctx)
    if action == "path":
        ctx.out.emit(
            {"path": str(path), "exists": path.is_file()},
            f"{path}{'' if path.is_file() else ' (missing: defaults apply)'}",
        )
    elif action == "show":
        existing_config_path(ctx.args.config)
        ctx.out.emit(ctx.cfg.raw, json.dumps(ctx.cfg.raw, indent=2, ensure_ascii=False))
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


COMMAND = register(
    CommandSpec(
        "config",
        "Show, create, edit or migrate the configuration",
        configure,
        run,
        mutates=False,
        interactive=("edit",),
        needs_config=False,
    )
)

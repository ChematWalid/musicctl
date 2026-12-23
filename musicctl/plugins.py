"""
User plugins: every `*.py` file in `~/.config/musicctl/plugins/`, run once per process.

A plugin registers things in the same registries the built-ins use. Plugins run with the
user's rights, so a directory or file that other users could change is refused. The directory
never depends on `-c` or the current directory: opening someone else's config must not run
their code. `[plugins] enabled = false` switches loading off.
"""

from __future__ import annotations

import logging
import os
import shlex
import stat
import sys
import tomllib
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import FunctionType, ModuleType
from typing import Any, Literal

from .commands.base import COMMANDS, CommandSpec
from .core import config
from .download.providers import URL_PROVIDERS, UrlProvider
from .errors import UsageError
from .formats import FORMATS, PlaylistFormat
from .health import CHECKS, Check
from .history import HISTORY, HistoryProvider
from .language.expr import FIELDS, Field
from .lyrics.sources import LYRIC_SOURCES, LyricSource
from .query.stages import STAGES, Stage
from .registry import Registry
from .remotes import REMOTES, Remote
from .services.home import SECTIONS
from .sinks import SINKS, Sink
from .smart.starters import STARTERS, Starter
from .sources import SOURCES
from .sources.base import Source
from .tagging import GENRE_PROVIDERS
from .tagging.base import GenreProvider

log = logging.getLogger("musicctl")

# Every extension point with the type its items must have. Importing them here also registers
# all built-ins first, so whatever appears while a plugin runs is the plugin's.
REGISTRIES: tuple[tuple[Registry[Any], Any], ...] = (
    (COMMANDS, CommandSpec),
    (SINKS, Sink),
    (FORMATS, PlaylistFormat),
    (URL_PROVIDERS, UrlProvider),
    (HISTORY, HistoryProvider),
    (CHECKS, Check),
    (SOURCES, Source),
    (FIELDS, Field),
    (STAGES, Stage),
    (STARTERS, Starter),
    (SECTIONS, FunctionType),
    (LYRIC_SOURCES, LyricSource),
    (GENRE_PROVIDERS, GenreProvider),
    (REMOTES, Remote),
)


@dataclass(frozen=True)
class PluginFile:
    """One plugin file: what it registered (kind -> names), or why it was not loaded."""

    path: Path
    problem: str = ""
    adds: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class Plugins:
    """The plugin directory and what came of loading it."""

    directory: Path
    state: Literal["loaded", "missing", "off", "refused"]
    problem: str = ""
    files: tuple[PluginFile, ...] = ()

    @property
    def problems(self) -> list[str]:
        """One message for everything that was refused or failed."""
        directory = [f"Plugins not loaded: {self.problem}"] if self.problem else []
        return directory + [f"Plugin {f.path} not loaded: {f.problem}" for f in self.files if f.problem]

    def log_problems(self) -> None:
        """Warn about every problem."""
        for problem in self.problems:
            log.warning("%s", problem)


_plugins: Plugins | None = None


def plugins_dir() -> Path:
    """`plugins/` next to the default config file."""
    return config.DEFAULT_CONFIG_PATH.parent / "plugins"


def load_user_plugins(config_path: Path | None, check: Callable[[], object]) -> Plugins:
    """
    Load the plugin directory (the first call only) and return the outcome.

    Args:
        config_path: The `-c` option; that config may switch plugins off.
        check: Called after each plugin; if it raises, the plugin is undone (a bad command
            definition would otherwise break the whole CLI).
    """
    global _plugins
    if _plugins is None:
        _plugins = _load_directory(plugins_dir(), config_path, check)
    return _plugins


def loaded_plugins() -> Plugins:
    """The outcome of `load_user_plugins`."""
    return _plugins or Plugins(plugins_dir(), "missing")


def _load_directory(directory: Path, config_path: Path | None, check: Callable[[], object]) -> Plugins:
    if not directory.is_dir():
        return Plugins(directory, "missing")
    try:
        if not _enabled(config.existing_config_path(config_path)):
            return Plugins(directory, "off")
        problem = untrusted(directory)
        paths = sorted(p for p in directory.glob("*.py") if p.name[0] not in "._")
    except (OSError, ValueError, UsageError) as exc:
        problem = str(exc)
    if problem:
        return Plugins(directory, "refused", problem)
    return Plugins(directory, "loaded", files=tuple(_load_file(p, check) for p in paths))


def _enabled(config_path: Path) -> bool:
    """`[plugins] enabled` (default on). Raises `ValueError` when it cannot tell."""
    if not config_path.is_file():
        return True
    section = tomllib.loads(config_path.read_text(encoding="utf-8")).get("plugins", {})
    enabled = section.get("enabled", True) if isinstance(section, dict) else None
    if not isinstance(enabled, bool):
        raise ValueError(f"[plugins] enabled in {config_path} must be true or false")
    return enabled


def untrusted(path: Path) -> str:
    """Why another user could change or replace `path` ("" when none can). Root is trusted."""
    for start in dict.fromkeys((path, path.resolve())):
        for p in (start, *start.parents):
            info = p.stat()
            if info.st_uid not in (0, os.geteuid()):
                return f"{p} belongs to another user"
            # In a sticky directory such as /tmp, others cannot replace what is ours.
            sticky = info.st_mode & stat.S_ISVTX and p not in (start, start.parent)
            if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH) and not sticky:
                return f"{p} is writable by other users (run: chmod go-w {shlex.quote(str(p))})"
    return ""


def _load_file(path: Path, check: Callable[[], object]) -> PluginFile:
    """Run one plugin; when anything is wrong with it, undo what it registered."""
    before = [(registry, dict(registry.items())) for registry, _type in REGISTRIES]
    module = ModuleType(f"musicctl_user_plugin_{path.stem}")
    module.__file__ = str(path)
    try:
        if problem := untrusted(path):
            return PluginFile(path, problem)
        sys.modules[module.__name__] = module  # dataclasses look their module up
        # Not importlib: it would run a cached .pyc whose permissions nobody checked.
        exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
        adds = _registered(before)
        check()
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - a broken plugin must not break the CLI; reported
        for registry, items in before:
            registry.restore(items)
        sys.modules.pop(module.__name__, None)
        lines = [f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename == str(path)]
        where = f"line {lines[-1]}: " if lines else ""
        return PluginFile(path, f"{where}{type(exc).__name__}: {exc}")
    return PluginFile(path, adds=adds)


def _registered(before: list[tuple[Registry[Any], dict[str, Any]]]) -> dict[str, list[str]]:
    """New names per registry kind. Raises `TypeError` for an item its registry cannot use."""
    adds: dict[str, list[str]] = {}
    for (registry, known), (_registry, wanted) in zip(before, REGISTRIES, strict=True):
        for name, item in registry.items():
            if name in known:
                continue
            if isinstance(item, type) or not isinstance(item, wanted):
                raise TypeError(f"{registry.kind} {name!r} must be an instance of {wanted.__name__}")
            adds.setdefault(registry.kind, []).append(name)
    return adds

"""Command interface, registry, and the per-invocation context."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..core.activity import Kind
from ..core.config import MusicConfig
from ..core.downloading import may_download
from ..core.lock import library_lock
from ..core.store import PlaylistStore
from ..ops.library.folders import refuse_missing
from ..ops.library.identity import remember
from ..registry import Registry
from ..ui.output import Output
from ..ui.progress import ProgressTracker, StepBar
from .built_in import BUILT_IN

if TYPE_CHECKING:
    from ..app import App


@dataclass(frozen=True)
class Context:
    """What a command receives: the wired app, parsed arguments, and an output writer."""

    app: App
    args: argparse.Namespace
    out: Output

    @property
    def cfg(self) -> MusicConfig:
        """Loaded configuration."""
        return self.app.cfg

    @property
    def store(self) -> PlaylistStore:
        """Canonical playlist store."""
        return self.app.store

    @property
    def dry_run(self) -> bool:
        """`--dry-run` was given."""
        return bool(self.args.dry_run)

    @contextmanager
    def changing(self) -> Iterator[None]:
        """Hold the library lock while something is changed (not in a dry run). It cannot be held twice."""
        if self.dry_run:
            yield
            return
        with library_lock(self.cfg.state_dir, timeout=self.args.lock_timeout):
            yield
            remember(self.cfg)

    def progress(self, total: int = 1) -> ProgressTracker:
        """Progress bar, disabled in JSON/quiet/dry-run modes."""
        return ProgressTracker(total=total, enabled=self.out.shows_progress and not self.dry_run)

    def steps(self) -> StepBar:
        """A step-progress bar for long operations (disabled in JSON/quiet mode)."""
        return StepBar(enabled=self.out.shows_progress)

    def refresh(self, playlists: list[str], skip: str = "") -> dict[str, bool]:
        """Refresh enabled sinks (except `skip`) for `playlists`, unless `--no-refresh` was given."""
        if not playlists or getattr(self.args, "no_refresh", False):
            return self.app.no_refresh_result()
        return self.app.refresh(playlists, dry_run=self.dry_run, skip=skip)


@dataclass(frozen=True)
class CommandSpec:
    """A subcommand.

    Attributes:
        name: Subcommand name.
        help: One-line help shown in `musicctl --help`.
        configure: Adds the command's own arguments to its parser.
        run: Executes the command and returns an exit code.
        aliases: Alternative names.
        mutates: Whether it changes the library (then it runs under the library lock). False also for commands
            that take the lock themselves, for as long as they change something.
        locks_itself: Whether it is `changing` the library itself, only around what it writes, since it takes long.
        interactive: Values of its `action` argument that need a terminal or run until stopped
            (`("*",)`: always); `musicctl serve` refuses them, unless the command has a
            `--background` option and it is given.
        needs_config: Whether the file given with `-c` must exist.
        title: What the activity log calls a run, in plain words, or a function that tells it from the
            arguments. "" means that the run is not recorded, because it only reads; without a title,
            commands that mutate are recorded under their `help`.
        kind: What sort of run it is for the activity log (see `core.activity.Entry`), or a function that
            tells it from the arguments.
        without_settings: Values of its `action` argument that also work with a config file that cannot be read
            (`("*",)`: always): then the last one that could be read counts, or the defaults.
        without_library: Values of its `action` argument that also work while a folder of the library is
            missing (`("*",)`: always); everything else is refused then.
        secrets: The values among the arguments that the activity log must not contain.
        check: Finds mistakes that the argument parser cannot see, such as in a filter, before any
            statement of a program runs. Gets the arguments and whether a user is there.
    """

    name: str
    help: str
    configure: Callable[[argparse.ArgumentParser], None]
    run: Callable[[Context], int]
    aliases: tuple[str, ...] = ()
    mutates: bool = True
    locks_itself: bool = False
    interactive: tuple[str, ...] = ()
    needs_config: bool = True
    without_settings: tuple[str, ...] = ()
    without_library: tuple[str, ...] = ()
    check: Callable[[argparse.Namespace, bool], object] | None = None
    title: str | Callable[[argparse.Namespace], str] | None = None
    secrets: Callable[[argparse.Namespace], list[str]] | None = None
    kind: Kind | Callable[[argparse.Namespace], Kind] = "change"

    def title_of(self, args: argparse.Namespace) -> str:
        """What the activity log calls a run with `args` ("": do not record it)."""
        if self.title is None:
            return self.help if self.mutates else ""
        return self.title if isinstance(self.title, str) else self.title(args)

    def kind_of(self, args: argparse.Namespace) -> Kind:
        """What sort of run it is with `args`."""
        return self.kind if isinstance(self.kind, str) else self.kind(args)

    def secrets_of(self, args: argparse.Namespace) -> list[str]:
        """The values in `args` that must not be recorded."""
        return [s for s in self.secrets(args) if s] if self.secrets else []

    def is_interactive(self, args: argparse.Namespace) -> bool:
        """Whether running it with `args` needs a terminal or never ends by itself."""
        if getattr(args, "background", False):
            return False
        return "*" in self.interactive or getattr(args, "action", None) in self.interactive

    def needs_settings(self, args: argparse.Namespace) -> bool:
        """Whether running it with `args` is wrong as long as the config file cannot be read."""
        return "*" not in self.without_settings and getattr(args, "action", None) not in self.without_settings

    def needs_library(self, args: argparse.Namespace) -> bool:
        """Whether running it with `args` reads or changes the songs or the playlists."""
        return "*" not in self.without_library and getattr(args, "action", None) not in self.without_library


def run_command(spec: CommandSpec, ctx: Context) -> int:
    """
    Run `spec`, holding the library lock when it mutates the library (and is not a dry run).

    Raises `MusicctlError` when it needs the library and the disk of that is gone.
    """
    if spec.needs_library(ctx.args):
        refuse_missing(ctx.cfg)
    with may_download(ctx.cfg.state_dir, ctx.args.lock_timeout):
        if not spec.mutates or spec.locks_itself:
            return spec.run(ctx)
        with ctx.changing():
            return spec.run(ctx)


COMMANDS: Registry[CommandSpec] = Registry("command", "musicctl.commands", BUILT_IN)


def commands_by_name() -> dict[str, CommandSpec]:
    """Every command under its name and its aliases."""
    return {name: spec for key, spec in COMMANDS.items() for name in (key, *spec.aliases)}


def register(spec: CommandSpec) -> CommandSpec:
    """Register `spec` in the command registry and return it."""
    return COMMANDS.register(spec.name, spec)

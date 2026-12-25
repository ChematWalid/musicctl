"""Command-line entry point: parser assembly, dispatch, error -> exit code."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Callable, Collection

from . import __version__
from .app import App, open_app
from .commands import COMMANDS, Context
from .commands.base import commands_by_name, run_command
from .commands.first_word import asked_for, expand_pipeline
from .commands.offering import installs_what_it_needs
from .core.config import load_config, resolve_config_path
from .core.full_disk import full_disk_told
from .core.jobs import JobCancelled
from .core.messages import TerminalFormatter
from .core.own import own_command
from .errors import (
    EXIT_CANCELLED,
    EXIT_PARTIAL,
    EXIT_USAGE,
    BrokenConfigError,
    MusicctlError,
    ProgramMissingError,
    UsageError,
)
from .global_options import add_global_options
from .ops.config_file import last_good, remember
from .platform.programs import complete_path
from .platform.text import reader_left, use_utf8
from .plugins import Plugins, load_user_plugins
from .raising_parser import RaisingParser
from .recording import recorded
from .ui.output import Output
from .ui.progress import BarAwareHandler
from .updates.mark import is_marked

log = logging.getLogger("musicctl")

EPILOG = """Examples:
  musicctl add 'Juno Reed - Harbour' -p Liked Party --at start
  musicctl add --from-playlist Gym -p Liked --at 10 --no-dupes
  musicctl recommend --from Liked --size 15 --save
  musicctl recommend --from-history -p Party --at end
  musicctl merge Gym Party -p Combined --at end --no-dupes
  musicctl dedupe Liked
  musicctl slice Liked Chill --artist 'Juno Reed' --random 25
  musicctl stats
  musicctl "recommend --genre synthwave | add Liked"
  musicctl "sync spotify ; from library where added<7 order by plays limit 20 | add New"
  musicctl list --where 'artist:alpha plays:0' | musicctl remove -p Liked
"""


def configure_logging(verbose: bool, quiet: bool) -> None:
    """Log to stderr at DEBUG (`-v`), ERROR (`-q`) or INFO."""
    level = logging.DEBUG if verbose else (logging.ERROR if quiet else logging.INFO)
    handler = BarAwareHandler(sys.stderr)
    handler.setFormatter(TerminalFormatter("%(levelname)s: %(message)s"))
    logging.basicConfig(level=level, handlers=[handler], force=True)


def build_parser(
    parser_class: type[argparse.ArgumentParser] = argparse.ArgumentParser,
    only: Collection[str] | None = None,
) -> argparse.ArgumentParser:
    """Assemble the parser from every registered command, or from those in `only`."""
    parser = parser_class(
        prog="musicctl",
        description="Manage a local music library and keep playlists in sync across players and services.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_global_options(parser, suppress_defaults=False)
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")

    common = argparse.ArgumentParser(add_help=False)
    add_global_options(common, suppress_defaults=True)

    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    for name in sorted(COMMANDS.names() if only is None else only):
        spec = COMMANDS.get(name)
        cmd_parser = sub.add_parser(spec.name, aliases=list(spec.aliases), parents=[common], help=spec.help)
        spec.configure(cmd_parser)
        cmd_parser.set_defaults(spec=spec)
    return parser


def _open(args: argparse.Namespace, open_library: Callable[[], App]) -> App:
    """The library. Settings that can be read are kept, for commands that must work when they no longer can."""
    try:
        app = open_library()
    except BrokenConfigError:
        if args.spec.needs_settings(args):
            raise
        return open_app(last_good(resolve_config_path(args.config)))
    if not args.dry_run:
        remember(app.cfg)
    return app


def dispatch(
    args: argparse.Namespace, argv: list[str], out: Output, open_library: Callable[[], App]
) -> tuple[int, BaseException | None]:
    """
    Run and record the parsed command.

    Returns its exit code and the expected error that ended it, if any.
    """
    try:
        app = _open(args, open_library)
        with recorded(app.cfg, args, argv, out) as outcome, full_disk_told():
            outcome.code = run_command(args.spec, Context(app=app, args=args, out=out))
        return outcome.code, None
    except MusicctlError as exc:
        log.error("%s", exc)
        out.needs = exc.program if isinstance(exc, ProgramMissingError) else ""
        return exc.exit_code, exc
    except (FileNotFoundError, ValueError) as exc:
        log.error("%s", exc)
        return EXIT_USAGE, exc
    except BrokenPipeError:
        raise
    except OSError as exc:
        if not reader_left(exc):
            log.error("%s", exc)
        return EXIT_PARTIAL, exc
    except JobCancelled as exc:
        return EXIT_CANCELLED, exc
    except KeyboardInterrupt as exc:
        log.error("Interrupted.")
        return EXIT_CANCELLED, exc


def load_plugins(argv: list[str]) -> Plugins:
    """
    Load the user's plugins. Runs before the full parser is built, so plugins can add commands.

    When `--config` has no value, the plugins of the default config are loaded; the full parser reports the
    error.
    """
    early = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    add_global_options(early, suppress_defaults=False)
    try:
        config = early.parse_known_args(argv)[0].config
    except argparse.ArgumentError:
        config = None

    def check() -> None:
        from .query.base import clauses

        build_parser().format_help()
        clauses()

    return load_user_plugins(config, check)


def refuse_secret_value(argv: list[str]) -> None:
    """Raise `UsageError` when a key or password may be among the arguments, before anything can repeat it."""
    if not any("config" in arg and not arg.startswith("--config") for arg in argv):
        return
    from .commands.config_secret import refuse_value

    parser = RaisingParser(add_help=False)
    add_global_options(parser, suppress_defaults=False)
    refuse_value(parser, argv)


def _tell_wrong(argv: list[str], command: str, exc: UsageError, plugins: Plugins | None = None) -> int:
    """Tell what is wrong with the arguments, as JSON if they ask for it, and return the exit code."""
    configure_logging(verbose=False, quiet=False)
    out = Output(json_mode="--json" in argv, command=command)
    if plugins:
        plugins.log_problems()
    log.error("%s", exc)
    out.finish(exc.exit_code, exc)
    return exc.exit_code


def _refused(argv: list[str]) -> int:
    """The exit code of `refuse_secret_value`, with its error told (0: nothing is wrong)."""
    try:
        refuse_secret_value(argv)
    except UsageError as exc:
        return _tell_wrong(argv, "config", exc)
    return 0


def _command_in(argv: list[str]) -> str:
    """The name of the command in arguments that cannot be parsed ("": there is none)."""
    known = commands_by_name()
    return next((known[word].name for word in argv if word in known), "")


def _output(args: argparse.Namespace) -> Output:
    return Output(json_mode=args.json_out, quiet=args.quiet, command=args.spec.name, dry_run=args.dry_run)


def _after_a_broken_update(argv: list[str]) -> None:
    """Bring the command and the GUI together again when an update was stopped, and begin again with what is there now."""
    if not is_marked():
        return
    from .updates.swap import repair

    try:
        if repair():
            os.execv(sys.executable, [*own_command(), *argv])
    except (OSError, MusicctlError) as exc:
        configure_logging(verbose=False, quiet=False)
        log.error("An update of musicctl was stopped in the middle and cannot be taken back: %s", exc)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns the process exit code."""
    try:
        try:
            return _run(argv)
        finally:
            print(end="", flush=True)
    except OSError as exc:
        if reader_left(exc):
            return EXIT_PARTIAL
        raise


def _run(argv: list[str] | None) -> int:
    """
    Parse and dispatch.

    Plugins come first: they can add stages and commands. An unknown command or option may be one that a
    broken plugin was meant to add.
    """
    use_utf8()
    complete_path()
    argv = sys.argv[1:] if argv is None else argv
    _after_a_broken_update(argv)
    if code := _refused(argv):
        return code
    plugins = load_plugins(argv)
    argv = expand_pipeline(argv)
    try:
        parser = build_parser(RaisingParser if "--json" in argv else argparse.ArgumentParser, asked_for(argv))
        args = parser.parse_args(argv)
    except UsageError as exc:
        return _tell_wrong(argv, _command_in(argv), exc, plugins)
    except SystemExit as exc:
        if exc.code:
            configure_logging(verbose=False, quiet=False)
            plugins.log_problems()
        raise
    configure_logging(args.verbose, args.quiet)
    out = _output(args)
    plugins.log_problems()

    def app() -> App:
        return open_app(load_config(args.config, must_exist=args.spec.needs_config))

    code, error = dispatch(args, argv, out, app)
    try:
        goes_on = installs_what_it_needs(args, out)
    except KeyboardInterrupt as exc:
        log.error("Interrupted.")
        code, error, goes_on = EXIT_CANCELLED, exc, False
    if goes_on:
        out.finish(code, error)
        out = _output(args)
        code, error = dispatch(args, argv, out, app)
    out.finish(code, error)
    return code

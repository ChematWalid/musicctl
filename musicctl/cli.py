"""Command-line entry point: global options, parser assembly, dispatch, error -> exit code."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from . import __version__
from .app import App, open_app
from .commands import COMMANDS, CommandSpec, Context
from .core.config import load_config
from .core.jobs import JobCancelled
from .core.lock import library_lock
from .errors import EXIT_CANCELLED, EXIT_USAGE, MusicctlError
from .plugins import Plugins, load_user_plugins
from .ui.output import Output
from .ui.progress import BarAwareHandler

log = logging.getLogger("musicctl")

EPILOG = """Examples:
  musicctl add 'Chase Atlantic - Friends' -p Liked YA --at start
  musicctl add --from-playlist Ezikiel -p Liked --at 10 --no-dupes
  musicctl recommend --from Liked --size 15 --save
  musicctl recommend --from-history -p YA --at end
  musicctl merge Ezikiel YA -p Combined --at end --no-dupes
  musicctl dedupe Liked
  musicctl slice Liked Chill --artist 'Chase Atlantic' --random 25
  musicctl stats
  musicctl "recommend --genre synthwave | add Liked"
  musicctl list --where 'artist:alpha plays:0' | musicctl remove -p Liked
"""


def configure_logging(verbose: bool, quiet: bool) -> None:
    """Log to stderr at DEBUG (`-v`), ERROR (`-q`) or INFO."""
    level = logging.DEBUG if verbose else (logging.ERROR if quiet else logging.INFO)
    handler = BarAwareHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    logging.basicConfig(level=level, handlers=[handler], force=True)


def add_global_options(parser: argparse.ArgumentParser, suppress_defaults: bool) -> None:
    """
    Register options accepted both before and after the subcommand.

    The subcommand copies use `argparse.SUPPRESS` defaults so they only set a value when
    the flag is actually given; otherwise they would overwrite what was parsed before
    the subcommand (e.g. `musicctl -c other.toml add ...` silently using the default config).
    """

    def default(value: object) -> object:
        return argparse.SUPPRESS if suppress_defaults else value

    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        default=default(None),
        help="Config file (default: ~/.config/musicctl/config.toml, else ~/.config/spotify-sync/config.toml)",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        default=default(False),
        help="Preview changes without modifying files",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", default=default(False), help="Enable debug logging"
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", default=default(False), help="Suppress non-error output"
    )
    parser.add_argument(
        "--lock-timeout",
        type=float,
        default=default(10.0),
        metavar="SECONDS",
        help="Wait this long for a running sync to release the library lock (default: 10)",
    )
    parser.add_argument(
        "--json",
        dest="json_out",
        action="store_true",
        default=default(False),
        help="Emit machine-readable JSON output",
    )


def build_parser(
    parser_class: type[argparse.ArgumentParser] = argparse.ArgumentParser,
) -> argparse.ArgumentParser:
    """Assemble the parser from every registered command."""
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
    for _name, spec in sorted(COMMANDS.items()):
        cmd_parser = sub.add_parser(spec.name, aliases=list(spec.aliases), parents=[common], help=spec.help)
        spec.configure(cmd_parser)
        cmd_parser.set_defaults(spec=spec)
    return parser


def run_command(spec: CommandSpec, ctx: Context) -> int:
    """Run `spec`, holding the library lock when it mutates the library (and is not a dry run)."""
    if not spec.mutates or ctx.dry_run:
        return spec.run(ctx)
    with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
        return spec.run(ctx)


def dispatch(
    args: argparse.Namespace, out: Output, open_library: Callable[[], App]
) -> tuple[int, BaseException | None]:
    """Run the parsed command; returns its exit code and the expected error that ended it, if any."""
    try:
        return run_command(args.spec, Context(app=open_library(), args=args, out=out)), None
    except MusicctlError as exc:
        log.error("%s", exc)
        return exc.exit_code, exc
    except (FileNotFoundError, ValueError) as exc:
        log.error("%s", exc)
        return EXIT_USAGE, exc
    except JobCancelled as exc:
        return EXIT_CANCELLED, exc
    except KeyboardInterrupt as exc:
        log.error("Interrupted.")
        return EXIT_CANCELLED, exc


def expand_pipeline(argv: list[str]) -> list[str]:
    """Let `musicctl "list Liked | add Mix"` stand for `musicctl query "..."`: no command name has a space."""
    skip = False
    for i, arg in enumerate(argv):
        if skip or arg.startswith("-"):
            skip = not skip and arg in ("-c", "--config", "--lock-timeout")
            continue
        return [*argv[:i], "query", *argv[i:]] if len(arg.split()) > 1 else argv
    return argv


def load_plugins(argv: list[str]) -> Plugins:
    """Load the user's plugins. Runs before the full parser is built, so plugins can add commands."""
    early = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    add_global_options(early, suppress_defaults=False)
    try:
        config = early.parse_known_args(argv)[0].config
    except argparse.ArgumentError:
        config = None  # the full parser reports it
    return load_user_plugins(config, check=lambda: build_parser().format_help())


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns the process exit code."""
    argv = expand_pipeline(sys.argv[1:] if argv is None else argv)
    plugins = load_plugins(argv)
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        if exc.code:  # an unknown command or option may be one that a broken plugin was meant to add
            configure_logging(verbose=False, quiet=False)
            plugins.log_problems()
        raise
    configure_logging(args.verbose, args.quiet)
    out = Output(json_mode=args.json_out, quiet=args.quiet, command=args.spec.name, dry_run=args.dry_run)
    plugins.log_problems()

    def app() -> App:
        return open_app(load_config(args.config, must_exist=args.spec.needs_config))

    code, error = dispatch(args, out, app)
    out.finish(code, error)
    return code

"""Command-line entry point: global options, parser assembly, dispatch, error -> exit code."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from . import __version__
from .app import App, open_app
from .commands import COMMANDS, Context
from .commands.base import commands_by_name, run_command
from .commands.config_secret import refuse_value
from .core.config import load_config, resolve_config_path
from .core.jobs import JobCancelled
from .core.messages import TerminalFormatter
from .errors import EXIT_CANCELLED, EXIT_USAGE, BrokenConfigError, MusicctlError, UsageError
from .language.expr import FIELDS
from .ops.config_file import last_good, remember
from .platform import folders
from .platform.programs import complete_path
from .platform.text import use_utf8
from .plugins import Plugins, load_user_plugins
from .query.base import RaisingParser, clauses
from .query.stages import STAGES
from .recording import recorded
from .ui.output import Output
from .ui.progress import BarAwareHandler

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
        help=f"Config file (default: {folders.CONFIG}/config.toml, else {folders.OLD_CONFIG}/config.toml)",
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
        with recorded(app.cfg, args, argv, out) as outcome:
            outcome.code = run_command(args.spec, Context(app=app, args=args, out=out))
        return outcome.code, None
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


def _continues(words: list[str]) -> bool:
    """Whether what follows the name of a command and stage is only right for the stage: `library where ...`."""
    if len(words) < 2 or not STAGES.get(words[0]).takes_clauses:
        return False
    follows = words[1].casefold()
    field = follows.removeprefix("--").partition("=")[0].replace("-", "_")
    return (
        follows == "|"
        or follows in {phrase.split()[0] for phrase in clauses()}
        or (follows.startswith("--") and field in FIELDS.names())
    )


def expand_pipeline(argv: list[str]) -> list[str]:
    """
    Let a program stand where a command is expected: `musicctl "list Liked | add Mix"`, which no
    command name can look like, and `musicctl from "My Mix" limit 5`, if `from` is a stage but not a
    command. The second keeps the words as the shell split them; options of `query` may be anywhere.
    """
    parser = argparse.ArgumentParser(add_help=False)
    add_global_options(parser, suppress_defaults=False)
    COMMANDS.get("query").configure(parser)

    def option_size(arg: str) -> int:
        """How many arguments the option `arg` takes up, itself included (0: not an option here)."""
        name, has_value, _value = arg.partition("=")
        action = parser._option_string_actions.get(name)
        return 0 if action is None else 1 if has_value or action.nargs == 0 else 2

    start = 0
    while start < len(argv) and argv[start].startswith("-"):
        start += option_size(argv[start]) or 1
    if start >= len(argv):
        return argv
    before, rest = argv[:start], argv[start:]
    if len(rest[0].split()) > 1:
        return [*before, "query", *rest]
    if rest[0] not in STAGES.names() or (rest[0] in commands_by_name() and not _continues(rest)):
        return argv
    options: list[str] = []
    words: list[str] = []
    while rest and rest[0] != "--":
        size = option_size(rest[0])
        (options if size else words).extend(rest[: size or 1])
        rest = rest[size or 1 :]
    return [*before, "query", "--words", *options, "--", *words, *rest]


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
    return load_user_plugins(config, check=lambda: (build_parser().format_help(), clauses()))


def refuse_secret_value(argv: list[str]) -> None:
    """Raise `UsageError` when a key or password may be among the arguments, before anything can repeat it."""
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


def main(argv: list[str] | None = None) -> int:
    """
    CLI entry point. Returns the process exit code.

    Plugins come first: they can add stages and commands. An unknown command or option may be one that a
    broken plugin was meant to add.
    """
    use_utf8()
    complete_path()
    argv = sys.argv[1:] if argv is None else argv
    if code := _refused(argv):
        return code
    plugins = load_plugins(argv)
    argv = expand_pipeline(argv)
    try:
        parser = build_parser(RaisingParser if "--json" in argv else argparse.ArgumentParser)
        args = parser.parse_args(argv)
    except UsageError as exc:
        return _tell_wrong(argv, _command_in(argv), exc, plugins)
    except SystemExit as exc:
        if exc.code:
            configure_logging(verbose=False, quiet=False)
            plugins.log_problems()
        raise
    configure_logging(args.verbose, args.quiet)
    out = Output(json_mode=args.json_out, quiet=args.quiet, command=args.spec.name, dry_run=args.dry_run)
    plugins.log_problems()

    def app() -> App:
        return open_app(load_config(args.config, must_exist=args.spec.needs_config))

    code, error = dispatch(args, argv, out, app)
    out.finish(code, error)
    return code

"""The options that every command takes."""

from __future__ import annotations

import argparse
from pathlib import Path

from .platform import folders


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

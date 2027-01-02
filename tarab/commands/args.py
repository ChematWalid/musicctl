"""Argument helpers shared by several commands."""

from __future__ import annotations

import argparse

from ..core.positions import position
from ..history import HISTORY
from ..ops.duplicates import DuplicatePolicy
from ..smart.context import default_history
from .base import Context


def add_dup_flags(parser: argparse.ArgumentParser) -> None:
    """`--no-dupes` / `--force` / `--move` (mutually exclusive)."""
    dup = parser.add_mutually_exclusive_group()
    dup.add_argument("--no-dupes", action="store_true", help="Skip songs already in target playlist")
    dup.add_argument("--force", action="store_true", help="Add without checking for duplicates")
    dup.add_argument("--move", action="store_true", help="Move existing entry to --at position")


def dup_mode(args: argparse.Namespace, default: DuplicatePolicy = "ask") -> DuplicatePolicy:
    """Duplicate policy selected by the flags from `add_dup_flags`."""
    if getattr(args, "no_dupes", False):
        return "skip"
    if getattr(args, "force", False):
        return "allow"
    if getattr(args, "move", False):
        return "move"
    return default


def add_position(parser: argparse.ArgumentParser, help_text: str, default: str | None = None) -> None:
    """`--at POS`. Without a `default` it is None when it is not given: see `position_for_new`."""
    said = default or "as the setting library.add_to says"
    parser.add_argument(
        "--at", default=default, type=position, metavar="POS", help=f"{help_text} (default: {said})"
    )


def add_no_pin(parser: argparse.ArgumentParser) -> None:
    """`--no-pin`."""
    parser.add_argument("--no-pin", action="store_true", help="Do not pin in local_additions.json")


def add_no_refresh(parser: argparse.ArgumentParser) -> None:
    """`--no-refresh`."""
    parser.add_argument("--no-refresh", action="store_true", help="Skip refreshing players (cliamp, MPD...)")


def add_target_playlists(
    parser: argparse.ArgumentParser, required: bool, help_text: str, metavar: str = "NAME"
) -> None:
    """`-p/--playlist/--into NAME [NAME ...]`."""
    parser.add_argument(
        "-p",
        "--playlist",
        "--into",
        nargs="+",
        required=required,
        default=[],
        metavar=metavar,
        help=help_text,
    )


def add_history_source(parser: argparse.ArgumentParser) -> None:
    """`--source NAME`."""
    parser.add_argument(
        "--source",
        choices=HISTORY.names(),
        default=None,
        help="Where the plays come from (default: [history] source, else all that are on this computer)",
    )


def history_source(ctx: Context) -> str:
    """`--source`, else `[history] source`, else every play on this computer."""
    return str(ctx.args.source or default_history(ctx.cfg))

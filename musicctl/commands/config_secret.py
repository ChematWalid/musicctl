"""`musicctl config secret`: which keys and passwords are set, and changing one, without ever showing it."""

from __future__ import annotations

import argparse
import re
import sys
import warnings
from getpass import GetPassWarning, getpass
from typing import Any

from ..actions import with_command
from ..core.secrets import SECRETS
from ..errors import UsageError
from ..settings import secrets
from .base import Context

NO_ARGUMENT = (
    "A key or password is never given as an argument: it would stay in the history of your terminal. If you just "
    "typed one, remove it from there. `config secret KEY` asks for it, or reads it from another program."
)
IN_A_PROGRAM = re.compile(r"""(?:^|[;\n(|])\s*["']?config["']?\s+(?:-\S+\s+(?:\S+\s+)?)*["']?secret""")
"""Where `config secret` stands in the text of a program."""
PROGRAMS = ("query", "q")


def _words(parser: argparse.ArgumentParser, argv: list[str]) -> list[str]:
    """What is no option in `argv`, and the options that `parser` does not know."""
    parser.add_argument("words", nargs="*")
    parser.add_argument("--clear", action="store_true")
    parser.add_argument("-h", "--help", action="store_true")
    found, more = parser.parse_known_args(argv)
    return [word for word in (*found.words, *more) if word != "--"]


def _is_secret(words: list[str]) -> bool:
    """Whether they begin `config secret`, or something that is meant so, such as `config secret=VALUE`."""
    return words[:1] == ["config"] and "".join(words[1:2]).startswith("secret")


def refuse_value(parser: argparse.ArgumentParser, argv: list[str]) -> None:
    """
    Raise `UsageError` for a `config secret` with more than a known key.

    To be called before `argv` is parsed: the errors of argparse and of the language repeat what they do not know.

    Args:
        parser: Knows the global options, and raises `UsageError`.
    """
    try:
        words = _words(parser, argv)
    except UsageError:
        words = next((argv[i:] for i in range(len(argv)) if _is_secret(argv[i:])), argv)
    if _is_secret(words):
        if words[1] != "secret" or len(words) > 3:
            raise UsageError(NO_ARGUMENT)
        for key in words[2:]:
            secrets.known(key)
    elif IN_A_PROGRAM.search(" ".join(words[1:] if words[:1] and words[0] in PROGRAMS else words)):
        raise UsageError("`config secret` is only a command of its own, not a part of a program.")


def _asked(label: str) -> str:
    """What is typed at a prompt that does not show it."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            return getpass(f"{label} (it is not shown): ")
        except EOFError:
            return ""
        except GetPassWarning:
            raise UsageError("This terminal cannot hide what is typed. Nothing was changed.") from None


def _read(label: str) -> str:
    """The value from the user or from another program."""
    if sys.stdin is None:
        return ""
    if sys.stdin.isatty():
        return _asked(label)
    try:
        return sys.stdin.read(secrets.MAX_CHARACTERS + len("\r\n"))
    except UnicodeDecodeError:
        pass
    raise UsageError("The value is no UTF-8 text. Nothing was changed.")


def _line(row: dict[str, Any]) -> str:
    where = "unknown" if row["set"] is None else f"set ({row['origin']})" if row["set"] else "not set"
    more = row["note"] or ("" if row["set"] else " ".join(filter(None, (row["help"], row["page"]))))
    return f"{row['key']:<22} {where:<18} {row['label']}{f'. {more}' if more else ''}"


def run(ctx: Context) -> int:
    """List them without KEY; else read one and save it, or remove it with `--clear`."""
    args = ctx.args
    if args.value is not None:
        raise UsageError(NO_ARGUMENT)
    if args.key is None:
        if args.clear:
            raise UsageError("Name the one to remove: `config secret KEY --clear`.")
        rows = secrets.states(ctx.cfg)
        ctx.out.emit({"secrets": rows}, "\n".join(map(_line, rows)))
        return 0
    label = SECRETS[secrets.known(args.key)].label
    value = None if args.clear else _read(label)
    row = secrets.change(ctx.cfg, args.key, value, ctx.dry_run, args.lock_timeout)
    done = "Removed" if args.clear else "Saved"
    text = " ".join(
        filter(None, (f"{done}: {label}." if not ctx.dry_run else f"{label}: it can be done.", row["note"]))
    )
    ctx.out.emit(row, text if args.clear else with_command(text, row["action"]))
    return 0

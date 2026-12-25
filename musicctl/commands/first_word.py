"""What the arguments begin with: a command, or a program. It tells without reading the other commands."""

from __future__ import annotations

import argparse

from ..global_options import add_global_options
from .base import COMMANDS, commands_by_name
from .built_in import ALSO_SOURCES


def asked_for(argv: list[str]) -> list[str] | None:
    """The command that `argv` begins with, or none for `--version`. `None` where all have to be known."""
    options = argparse.ArgumentParser(add_help=False)
    add_global_options(options, suppress_defaults=False)
    place = 0
    while place < len(argv) and (size := _option_size(options, argv[place])):
        place += size
    if argv[place : place + 1] in (["-V"], ["--version"]):
        return []
    word = "".join(argv[place : place + 1])
    return [word] if COMMANDS.is_built_in(word) else None


def _option_size(parser: argparse.ArgumentParser, arg: str) -> int:
    """How many arguments the option `arg` takes up, itself included (0: not an option of `parser`)."""
    name, has_value, _value = arg.partition("=")
    action = parser._option_string_actions.get(name)
    return 0 if action is None else 1 if has_value or action.nargs == 0 else 2


def _continues(words: list[str]) -> bool:
    """Whether what follows the name of a command and stage is only right for the stage: `library where ...`."""
    from ..language.expr import FIELDS
    from ..query.base import clauses
    from ..query.stages import STAGES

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
    asked = asked_for(argv)
    if asked is not None and not ALSO_SOURCES.intersection(asked):
        return argv
    from ..query.stages import STAGES

    parser = argparse.ArgumentParser(add_help=False)
    add_global_options(parser, suppress_defaults=False)
    COMMANDS.get("query").configure(parser)

    start = 0
    while start < len(argv) and argv[start].startswith("-"):
        start += _option_size(parser, argv[start]) or 1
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
        size = _option_size(parser, rest[0])
        (options if size else words).extend(rest[: size or 1])
        rest = rest[size or 1 :]
    return [*before, "query", "--words", *options, "--", *words, *rest]

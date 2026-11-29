"""`musicctl completion zsh|bash|tcsh`: print a shell completion script."""

from __future__ import annotations

import argparse
import sys

import shtab

from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `completion`."""
    p.add_argument("shell", choices=["zsh", "bash", "tcsh"], help="Shell to generate for")


def run(ctx: Context) -> int:
    """Print the script (install: `musicctl completion zsh > ~/.zfunc/_musicctl`)."""
    from ..cli import build_parser  # imported here: the CLI module imports this package

    sys.stdout.write(shtab.complete(build_parser(), shell=ctx.args.shell))
    return 0


COMMAND = register(
    CommandSpec(
        "completion", "Print a shell completion script (zsh, bash, tcsh)", configure, run, mutates=False
    )
)

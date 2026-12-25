"""A program that a command lacks is offered in the terminal."""

from __future__ import annotations

import argparse
import sys

from ..ui.output import Output


def installs_what_it_needs(args: argparse.Namespace, out: Output) -> bool:
    """
    Whether the program that the command lacked is there now, so that it can run again.

    Only somebody at a terminal is asked: never a timer, a pipe, or a program that reads JSON.
    """
    if out.json_mode or args.dry_run or not (sys.stdin.isatty() and sys.stderr.isatty()):
        return False
    from ..services import installing

    offer = next((it for it in installing.offers() if it.name == out.needs), None)
    if offer is None or offer.state == "impossible":
        return False
    what = args.spec.title_of(args) or f"musicctl {args.spec.name}"
    brings = f" It brings {offer.brings}, which it needs." if offer.brings else ""
    print(f"{what}: this needs {offer.title}.{brings}", file=sys.stderr)
    if not _agrees():
        return False
    print(f"Installing {offer.title}. This can take some minutes.", file=sys.stderr)
    problem = installing.install(offer.name).problem
    if problem:
        by_hand = ", then ".join(offer.steps)
        print(f"{offer.title} is not installed. {problem}\nBy hand: {by_hand}", file=sys.stderr)
    return not problem


def _agrees() -> bool:
    """The end of the input (Ctrl+D) is a no."""
    try:
        return input("Install it now? [y/N] ").strip().lower().startswith("y")
    except EOFError:
        print(file=sys.stderr)
        return False

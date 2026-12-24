"""spotDL is offered where a command turns out to need it."""

from __future__ import annotations

import argparse
import sys

from ..errors import MusicctlError
from ..services import installing
from ..ui.output import Output


def installs_spotdl(args: argparse.Namespace, out: Output, error: BaseException | None) -> bool:
    """
    Whether spotDL is there now, so that the command that ended with `error` can run again.

    Only somebody at a terminal is asked: never a timer, a pipe, or a program that reads JSON.
    """
    if not isinstance(error, MusicctlError) or error.action != "install_spotdl":
        return False
    if out.json_mode or args.dry_run or not (sys.stdin.isatty() and sys.stderr.isatty()):
        return False
    offer = next(it for it in installing.offers() if it.name == "spotdl")
    if offer.state == "impossible":
        return False
    what = args.spec.title_of(args) or f"musicctl {args.spec.name}"
    brings = f" It brings {offer.brings}, which it needs." if offer.brings else ""
    print(f"{what}: this needs spotDL.{brings}", file=sys.stderr)
    if not input("Install it now? [y/N] ").strip().lower().startswith("y"):
        return False
    print("Installing spotDL. This can take some minutes.", file=sys.stderr)
    problem = installing.install("spotdl").problem
    if problem:
        print(f"spotDL is not installed. {problem}\nBy hand: {', then '.join(offer.steps)}", file=sys.stderr)
    return not problem

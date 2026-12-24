"""Installing the programs that musicctl uses, with the package manager that is here."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field

from ..core import jobs
from ..errors import MusicctlError
from ..platform.programs import UNATTENDED, find_program
from .setup import PROGRAMS, TOOLS, Program, install_steps

_LETTERS = re.compile(r"[^\W\d_]{2}")
"""What a line of a progress bar does not have."""
NOT_TICKED = "Not ticked, as you may not use them. musicctl offers it again when you do."


@dataclass(frozen=True)
class Offer:
    """
    One line of a page that offers to install programs.

    Attributes:
        state: `installed`, `needed`, `optional` (not ticked by itself), or `impossible`: only the user can install
            it here.
        text: What to say about it.
        steps: The commands that install it, for a terminal.
        brings: What it needs, and what comes with it ("": nothing).
    """

    name: str
    state: str
    text: str
    steps: list[str] = field(default_factory=list)
    brings: str = ""


@dataclass(frozen=True)
class Installed:
    """What came of it. `problem` is "" when it is there now."""

    name: str
    problem: str


def is_there(program: Program) -> bool:
    """Whether musicctl finds it."""
    try:
        return bool(program.find())
    except MusicctlError:
        return False


def offers() -> list[Offer]:
    """Each program, and whether it can be installed without the user doing anything."""
    return [_offer(name, program) for name, program in PROGRAMS.items()]


def _offer(name: str, program: Program) -> Offer:
    text = f"{name}, for {program.purpose}."
    if is_there(program):
        return Offer(name, "installed", f"{text} Already installed.")
    steps = install_steps(program.packages)
    if by_hand := _by_hand(steps, program.page):
        return Offer(name, "impossible", f"{text} {by_hand}", steps)
    brings = next((tool for tool in TOOLS if len(steps) > 1 and tool in program.packages), "")
    also = f" It brings {brings}, which it needs." if brings else ""
    if program.ticked:
        return Offer(name, "needed", text + also, steps, brings)
    return Offer(name, "optional", f"{text}{also} {NOT_TICKED}", steps, brings)


def _by_hand(steps: list[str], page: str) -> str:
    """What the user has to do ("" when musicctl can do it): a package manager that asks for a password is not started."""
    if not steps:
        return f"It cannot be installed from here. See {page}"
    asks = next((step for step in steps if step.split()[0] not in UNATTENDED), "")
    return f"Install it in a terminal: {asks}" if asks else ""


def install(name: str) -> Installed:
    """Install one of `PROGRAMS` with all that it needs. It may take minutes."""
    program = PROGRAMS[name]
    if is_there(program):
        return Installed(name, "")
    steps = install_steps(program.packages)
    problem = _by_hand(steps, program.page) or next(filter(None, map(_run, steps)), "")
    if is_there(program):
        return Installed(name, "")
    return Installed(name, problem or "It was installed, but musicctl does not find it.")


def _run(step: str) -> str:
    """Carry out a line of `install_steps`, and return why it did not work ("" if it did)."""
    tool, *words = step.split()
    path = find_program(tool)
    if path is None:
        return f"{tool} is not there."
    try:
        done = jobs.run(
            [path, *words, *UNATTENDED[tool]],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            errors="replace",
        )
    except OSError as exc:
        return f"{tool} did not start: {exc.strerror or exc}"
    lines = [line.strip() for line in re.split(r"[\r\n]+", done.stdout) if _LETTERS.search(line)]
    return f"{tool}: {lines[-1] if lines else f'it ended with {done.returncode}'}" if done.returncode else ""

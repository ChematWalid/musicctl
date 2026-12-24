"""Interactive selection with fzf (used when a required name is omitted in a terminal)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from ..core.own import own_command
from ..download.tools import find_bin
from ..platform.programs import command_line, find_program

if TYPE_CHECKING:
    from ..smart.context import Candidate


def can_pick() -> bool:
    """True when both stdin and stdout are terminals and fzf is installed."""
    return sys.stdin.isatty() and sys.stdout.isatty() and find_program("fzf") is not None


def pick(options: list[str], prompt: str, multi: bool = False) -> list[str]:
    """Let the user choose with fzf; returns [] if cancelled or unavailable."""
    if not options or not can_pick():
        return []
    cmd = [find_bin("fzf"), f"--prompt={prompt}> ", "--height=40%", "--reverse"] + (
        ["--multi"] if multi else []
    )
    proc = subprocess.run(cmd, input="\n".join(options), capture_output=True, encoding="utf-8", check=False)
    return [line for line in proc.stdout.splitlines() if line] if proc.returncode == 0 else []


def can_pick_tracks() -> bool:
    """True when fzf can draw: it uses the terminal directly, so stdout may be a pipe."""
    return sys.stderr.isatty() and find_program("fzf") is not None


def pick_tracks(tracks: list[Candidate], config: Path | None) -> list[Candidate]:
    """Let the user choose library tracks (Tab selects several) next to a `musicctl show` preview."""
    if not tracks or not can_pick_tracks():
        return []
    lines = [f"{i}\t{t.filename}\t{' '.join(t.label.split())}" for i, t in enumerate(tracks)]
    musicctl = [*own_command(), *(["-c", str(config)] if config else [])]
    preview = f"{command_line(musicctl)} show -- {{2}}"
    cmd = [
        find_bin("fzf"),
        "--multi",
        "--reverse",
        "--delimiter=\t",
        "--with-nth=3..",
        f"--preview={preview}",
    ]
    proc = subprocess.run(cmd, input="\n".join(lines), stdout=subprocess.PIPE, encoding="utf-8", check=False)
    return [tracks[int(line.split("\t", 1)[0])] for line in proc.stdout.splitlines() if line]

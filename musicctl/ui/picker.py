"""Interactive selection with fzf (used when a required name is omitted in a terminal)."""

from __future__ import annotations

import shutil
import subprocess
import sys


def can_pick() -> bool:
    """True when both stdin and stdout are terminals and fzf is installed."""
    return sys.stdin.isatty() and sys.stdout.isatty() and shutil.which("fzf") is not None


def pick(options: list[str], prompt: str, multi: bool = False) -> list[str]:
    """Let the user choose with fzf; returns [] if cancelled or unavailable."""
    if not options or not can_pick():
        return []
    cmd = ["fzf", f"--prompt={prompt}> ", "--height=40%", "--reverse"] + (["--multi"] if multi else [])
    proc = subprocess.run(cmd, input="\n".join(options), capture_output=True, text=True, check=False)
    return [line for line in proc.stdout.splitlines() if line] if proc.returncode == 0 else []

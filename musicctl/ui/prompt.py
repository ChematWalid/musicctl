"""Interactive prompts (always safe to call when stdin is not a TTY)."""

from __future__ import annotations

import sys

from ..errors import CancelledError
from ..ops.duplicates import DuplicatePolicy
from .plural import count


def ask_duplicate_policy(policy: DuplicatePolicy, dup_count: int, target: str) -> DuplicatePolicy:
    """
    Resolve `ask` into a concrete policy.

    Without duplicates, or for any non-`ask` policy, returns `policy` unchanged. Without a
    TTY, `ask` becomes `skip`.

    Raises:
        CancelledError: If the user chooses to cancel.
    """
    if dup_count <= 0 or policy != "ask":
        return policy
    if not sys.stdin.isatty():
        return "skip"
    answer = input(
        f"Found {count(dup_count, 'duplicate')} already in '{target}'. [s]kip / [k]eep / [c]ancel? "
    )
    choice = answer.strip().lower()
    if choice.startswith("k"):
        return "allow"
    if choice.startswith("c"):
        raise CancelledError("Cancelled by user.")
    return "skip"


def confirm(danger: str) -> None:
    """Ask before something that has a `danger` ("": none). Without a TTY nobody is asked. Raises `CancelledError`."""
    if not danger or not sys.stdin.isatty():
        return
    if not input(f"{danger}\nGo on? [y/N] ").strip().lower().startswith("y"):
        raise CancelledError("Nothing was changed.")

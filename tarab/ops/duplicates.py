"""Duplicate-handling policy shared by every operation that inserts tracks."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

type DuplicatePolicy = Literal["ask", "skip", "allow", "move"]
"""`ask` prompts; `skip` keeps the existing entry; `allow` inserts again; `move` repositions."""

type PolicyResolver = Callable[[DuplicatePolicy, int, str], DuplicatePolicy]
"""Called as `resolver(policy, duplicate_count, playlist_name)`; turns `ask` into a decision."""


def keep_policy(policy: DuplicatePolicy, dup_count: int, target: str) -> DuplicatePolicy:
    """Non-interactive resolver: `ask` behaves like `skip`."""
    return "skip" if policy == "ask" else policy

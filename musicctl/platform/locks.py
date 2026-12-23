"""Locking a file, so that one process at a time does something."""

from .posix.locks import holder, release, take

__all__ = ["holder", "release", "take"]

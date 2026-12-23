"""Talking to a program on this computer that waits at an address in a folder."""

from .posix.ipc import MAX_ADDRESS, connect

__all__ = ["MAX_ADDRESS", "connect"]

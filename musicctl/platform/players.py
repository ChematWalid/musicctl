"""Players in the background: starting one, and whether it still runs."""

from .posix.players import alive, end, folders, owns, read_output, start

__all__ = ["alive", "end", "folders", "owns", "read_output", "start"]

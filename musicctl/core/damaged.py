"""A file with choices of the user that is damaged: it is never taken for an empty one, which would be saved."""

from __future__ import annotations

from pathlib import Path

from ..errors import MusicctlError


class DamagedFileError(MusicctlError):
    """
    A file in the state folder cannot be understood.

    Args:
        path: The file.
        holds: What is in it, for everybody: `which playlists are at the top`.
        lost: What happens without it, as whole sentences.
        reason: The words of the parser.
    """

    action = "set_aside"

    def __init__(self, path: Path, holds: str, lost: str, reason: object) -> None:
        super().__init__(f"musicctl cannot read {holds}: {path} is damaged ({reason}).")
        self.path, self.holds, self.lost = path, holds, lost

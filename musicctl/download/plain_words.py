"""Which names spotDL takes for words to search, and not for a file, an option, a link or a whole library."""

from __future__ import annotations

import re

from ..errors import MusicctlError

_MORE_THAN_WORDS = re.compile(
    r"^\s*-|\.spotdl|(album|playlist|artist):|open\.spotify\.com|spotify\.link|youtube\.com"
    r"|^\s*(saved|all-(user|saved)-[\w-]+)\s*$",
    re.IGNORECASE,
)
"""By `utils/search.py` and `utils/arguments.py` of spotDL 4.6. Links are known by their host: it rewrites the rest."""


def plain_words(name: str) -> str:
    """
    `name`, which may come from a file of somebody else, if spotDL only searches for it.

    Raises:
        MusicctlError: If spotDL would open, follow or download something else, or run with another option.
    """
    if _MORE_THAN_WORDS.search(name):
        raise MusicctlError(f"spotDL would not take “{name}” for the name of a song, so it was not asked.")
    return name

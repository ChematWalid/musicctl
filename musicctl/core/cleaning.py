"""Song names: which version of a song a text names, and names without download noise."""

from __future__ import annotations

import re

_VERSION_WORD = re.compile(
    r"\b(live|(re)?mix|acoustic|unplugged|slowed|sped|speed|nightcore|reverb|8d|instrumental|karaoke|cover|demo"
    r"|edit|extended|version|vip|bootleg|mashup|orchestral|stripped|clean|reprise)\b",
    re.IGNORECASE,
)
_CHANNEL_SUFFIX = re.compile(r"\s+-\s+Topic$|\s*VEVO$")


def version_words(text: str) -> frozenset[str]:
    """Words in `text` that mark another recording of a song: live, remix, acoustic, slowed..."""
    return frozenset(m.group().casefold() for m in _VERSION_WORD.finditer(text))


def clean_artist(artist: str) -> str:
    """`artist` without YouTube's channel suffixes ("X - Topic", "XVEVO")."""
    return _CHANNEL_SUFFIX.sub("", artist).strip() or artist

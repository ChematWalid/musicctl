"""Filename sanitising and Unicode-safe matching keys."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from ..platform.names import usable

AUDIO_EXTENSIONS = frozenset({".mp3", ".opus", ".flac", ".m4a", ".ogg", ".wav"})
KEPT_KEYS = 1 << 15
"""How many texts the comparisons remember: `musicctl serve` compares the same library again and again."""
_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_NOISE = re.compile(
    r"\s*[\(\[](official|audio|lyrics?|video|hq|hd|(\d{4}\s+)?remaster(ed)?|feat\.?|ft\.?|featuring|\d+(?=[\)\]]))\b[^\)\]]*[\)\]]"
    r"|\s+(feat|ft)\.\s[^\(\[]*"
    r"|\s+-\s+(\d{4}\s+)?remaster(ed)?\b.*$",
    re.IGNORECASE,
)


_NOT_ALPHANUMERIC = re.compile(r"[\W_]+")


def strip_noise(text: str) -> str:
    """`text` without "(Official Audio)", "[HD]", "(feat. X)", "- 2011 Remaster" and similar.

    Version markers such as "(Live)" or "(10 Minute Version)" stay: those are different recordings.
    """
    return _NOISE.sub("", text).strip() or text


@lru_cache(maxsize=KEPT_KEYS)
def normalize_key(text: str) -> str:
    """Casefolded alphanumerics only; keeps non-Latin letters (Arabic, Japanese, Cyrillic...)."""
    return _NOT_ALPHANUMERIC.sub("", text.casefold())


_SAME_LETTERS = str.maketrans({"\u0649": "\u064a", "\u0629": "\u0647", "\u0640": None})
"""
What Arabic writes in two ways: alef maksura as yeh, teh marbuta as heh; and the line that stretches a word.
"""


def fold(text: str) -> str:
    """
    Casefolded text without accents or Arabic vowel marks, for forgiving comparisons.

    Arabic letters that are often written as another one count as that: all forms of alef are one letter. What
    follows a text of plain letters is slow, and only for other scripts.
    """
    if text.isascii():
        return text.lower()
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).translate(_SAME_LETTERS)


def sort_text(text: str) -> str:
    """`text` as it is compared: without case, accents and a leading "The"."""
    folded = " ".join(fold(text).split())
    return folded.removeprefix("the ") or folded


def sanitize_filename(name: str, fallback: str = "Unknown") -> str:
    """Replace filesystem-unsafe characters with `_` and trim dots/spaces; no name of a device on Windows."""
    cleaned = _UNSAFE_CHARS.sub("_", name).strip(" .")
    return usable(cleaned or fallback)

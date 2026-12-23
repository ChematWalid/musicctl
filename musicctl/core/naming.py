"""Filename sanitising and Unicode-safe matching keys."""

from __future__ import annotations

import re
import unicodedata

AUDIO_EXTENSIONS = frozenset({".mp3", ".opus", ".flac", ".m4a", ".ogg", ".wav"})
_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_NOISE = re.compile(
    r"\s*[\(\[](official|audio|lyrics?|video|hq|hd|(\d{4}\s+)?remaster(ed)?|feat\.?|ft\.?|featuring|\d+(?=[\)\]]))\b[^\)\]]*[\)\]]"
    r"|\s+(feat|ft)\.\s[^\(\[]*"
    r"|\s+-\s+(\d{4}\s+)?remaster(ed)?\b.*$",
    re.IGNORECASE,
)


def strip_noise(text: str) -> str:
    """`text` without "(Official Audio)", "[HD]", "(feat. X)", "- 2011 Remaster" and similar.

    Version markers such as "(Live)" or "(10 Minute Version)" stay: those are different recordings.
    """
    return _NOISE.sub("", text).strip() or text


def normalize_key(text: str) -> str:
    """Casefolded alphanumerics only; keeps non-Latin letters (Arabic, Japanese, Cyrillic...)."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


# What Arabic writes in two ways: alef maksura as yeh, teh marbuta as heh; and the line that stretches a word.
_SAME_LETTERS = str.maketrans({"\u0649": "\u064a", "\u0629": "\u0647", "\u0640": None})


def fold(text: str) -> str:
    """
    Casefolded text without accents or Arabic vowel marks, for forgiving comparisons.

    Arabic letters that are often written as another one count as that: all forms of alef are one letter.
    """
    if text.isascii():
        return text.lower()  # the slow part below is for whole lyrics in other scripts
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).translate(_SAME_LETTERS)


def sort_text(text: str) -> str:
    """`text` as it is compared: without case, accents and a leading "The"."""
    folded = " ".join(fold(text).split())
    return folded.removeprefix("the ") or folded


def sanitize_filename(name: str, fallback: str = "Unknown") -> str:
    """Replace filesystem-unsafe characters with `_` and trim dots/spaces."""
    cleaned = _UNSAFE_CHARS.sub("_", name).strip(" .")
    return cleaned or fallback

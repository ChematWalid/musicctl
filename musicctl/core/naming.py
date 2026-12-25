"""Filename sanitising and Unicode-safe matching keys."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from hashlib import sha256

from ..platform.names import usable

AUDIO_EXTENSIONS = frozenset({".mp3", ".opus", ".flac", ".m4a", ".ogg", ".wav"})
ARTIST_BYTES, TITLE_BYTES = 80, 140
"""The most in the name of a file. File systems allow 255 for all of it, with a number and the endings."""
KEPT_KEYS = 1 << 15
"""How many texts the comparisons remember: `musicctl serve` compares the same library again and again."""
_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_NOISE = re.compile(
    r"\s*[\(\[](official|audio|lyrics?|video|hq|hd|(\d{4}\s+)?remaster(ed)?|feat\.?|ft\.?|featuring|(19|20)\d\d(?=[\)\]]))\b[^\)\]]*[\)\]]"
    r"|\s+(feat|ft)\.\s[^\(\[]*"
    r"|\s+-\s+(\d{4}\s+)?remaster(ed)?\b.*$",
    re.IGNORECASE,
)


_COPY = re.compile(r"\s*[\(\[]\d{1,3}[\)\]]$")

VERSIONS = re.compile(
    r"\b(live|remix|cover|sped[\s-]*up|slowed|instrumental|acoustic|karaoke|nightcore|reverb|demo|8d|extended"
    r"|orchestral|unplugged|tribute|mashup)(?:ed|e?s)?\b",
    re.IGNORECASE,
)
"""Words that name another version."""
_KEPT = re.compile(rf"{VERSIONS.pattern}|\b(?:edit|mix|bootleg|vip|stripped|reprise)\b", re.IGNORECASE)
_GUEST = re.compile(r"\s*[\(\[]?(?:feat|ft|featuring)\b", re.IGNORECASE)

_NOT_ALPHANUMERIC = re.compile(r"[\W_]+")


def strip_noise(text: str) -> str:
    """`text` without "(Official Audio)", "[HD]", "(feat. X)", "- 2011 Remaster" and similar.

    Version markers such as "(Live)" or "(10 Minute Version)" stay: those are different recordings. Of
    "(Official Live Video)", "(Live)" stays.
    """
    return _NOISE.sub(_versions_in, text).strip() or text


def without_copy_number(stem: str) -> str:
    """The name of a file without the number that a second download gets: "Song (1)". A title may have one too."""
    return _COPY.sub("", stem) or stem


def _versions_in(noise: re.Match[str]) -> str:
    """What stays of `noise`; the name of a guest, such as "Cover Drive", is no version."""
    words = [] if _GUEST.match(noise[0]) else [word[0] for word in _KEPT.finditer(noise[0])]
    return f" ({' '.join(words)})" if words else ""


@lru_cache(maxsize=KEPT_KEYS)
def normalize_key(text: str) -> str:
    """
    Casefolded alphanumerics only; keeps non-Latin letters (Arabic, Japanese, Cyrillic...).

    A letter and its accent may be two characters, as in names from a Mac: they count as one.
    """
    return _NOT_ALPHANUMERIC.sub("", unicodedata.normalize("NFC", text).casefold())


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


def is_text(name: str) -> bool:
    """Whether the name of a file is text; one from an old disk or archive can have bytes that are none."""
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True


def sort_text(text: str) -> str:
    """`text` as it is compared: without case, accents and a leading "The"."""
    folded = " ".join(fold(text).split())
    return folded.removeprefix("the ") or folded


def sanitize_filename(name: str, fallback: str = "Unknown") -> str:
    """Replace filesystem-unsafe characters with `_` and trim dots/spaces; no name of a device on Windows."""
    cleaned = _UNSAFE_CHARS.sub("_", name).strip(" .")
    return usable(cleaned or fallback)


def _cut(name: str, limit: int) -> str:
    """`name` for a file, in at most `limit` bytes. A cut one ends with letters of its own, as others begin alike."""
    whole = sanitize_filename(name)
    if len(whole.encode()) <= limit:
        return whole
    own = f" {sha256(whole.encode()).hexdigest()[:6]}"
    return whole.encode()[: limit - len(own)].decode(errors="ignore").rstrip(" .") + own


def file_artist(artist: str) -> str:
    """The artist as it is in the name of a file."""
    return _cut(artist, ARTIST_BYTES)


def file_title(title: str) -> str:
    """The title as it is in the name of a file."""
    return _cut(title, TITLE_BYTES)


def file_stem(artist: str, title: str) -> str:
    """The name of the file of a song, without its ending."""
    return f"{file_artist(artist)} - {file_title(title)}"


def name_key(stem: str) -> str:
    """To compare names of files. With a title without letters ("!!!"), the name counts as it is written."""
    title = stem.partition(" - ")[2] or stem
    return normalize_key(stem) if normalize_key(title) else sanitize_filename(stem).casefold()

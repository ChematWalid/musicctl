"""
Right-to-left text for terminals that do no shaping or bidi themselves (Alacritty, kitty...).

Arabic is reshaped into its connected presentation forms, and each line is laid out in
visual order: in a right-to-left line the words run right to left, while embedded
left-to-right runs (English words, numbers) keep their own order.
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

import arabic_reshaper

_TOKEN = re.compile(r"\S+")
_MIRROR = str.maketrans("()[]{}<>«»\u2039\u203a", ")(][}{><»«\u203a\u2039")
"""Bidi mirroring: paired punctuation flips when a right-to-left run is drawn reversed."""
_TERMINALS_WITH_BIDI = ("KONSOLE_VERSION", "MLTERM")


@dataclass(frozen=True)
class VisualToken:
    """A word placed for display.

    Attributes:
        index: Position of the word in logical (reading) order.
        text: Glyphs in left-to-right drawing order.
        rtl: True for right-to-left words (fill them from the right).
    """

    index: int
    text: str
    rtl: bool


def terminal_mode() -> str:
    """
    How much right-to-left work the terminal does, hence how much is left to us:
    `off` (full bidi: Konsole, mlterm), `kitty` (joins and flips the Arabic letters of each word,
    nothing else: we order the words, and the punctuation and digits attached to them), or
    `visual` (nothing: Alacritty...; we do everything).
    """
    if any(os.environ.get(var) for var in _TERMINALS_WITH_BIDI):
        return "off"
    return "kitty" if os.environ.get("TERM") == "xterm-kitty" else "visual"


def _direction(text: str) -> str | None:
    for ch in text:
        kind = unicodedata.bidirectional(ch)
        if kind in ("R", "AL"):
            return "rtl"
        if kind == "L":
            return "ltr"
    return None


def has_rtl(text: str) -> bool:
    """Whether `text` contains right-to-left letters."""
    return any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in text)


_LTR_CHAR = re.compile(r"[0-9\u0660-\u0669\u06F0-\u06F9A-Za-z\u00C0-\u024F]")


@lru_cache(maxsize=4096)
def visual_word(word: str) -> str:
    """
    One word shaped and in drawing order: Arabic joined and reversed, while Latin letters and
    digits keep their order. Characters are classified one by one (punctuation goes with the
    right-to-left side), exactly like the cliamp plugin.
    """
    if not has_rtl(word):
        return word
    runs: list[list[str]] = []
    for ch in arabic_reshaper.reshape(word):
        ltr = bool(_LTR_CHAR.match(ch))
        if runs and bool(_LTR_CHAR.match(runs[-1][0])) == ltr:
            runs[-1].append(ch)
        else:
            runs.append([ch])
    return "".join(
        "".join(run) if _LTR_CHAR.match(run[0]) else _reverse("".join(run)) for run in reversed(runs)
    )


_KITTY_RUN = re.compile(
    r"(?P<rtl>[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFC]+)|(?P<ltr>[0-9A-Za-z\u00C0-\u024F]+)|."
)
"""What kitty flips as one piece: letters, and the Arabic comma, question mark and digits."""


@lru_cache(maxsize=4096)
def _kitty_word(word: str) -> str:
    """
    One word of a right-to-left run for kitty: its parts in drawing order, Arabic letters in
    reading order. Vowel marks are dropped as in `visual_word`: they take no cell of their own.
    """
    letters = "".join(ch for ch in word if not unicodedata.combining(ch))
    parts = [m.group() if m.lastgroup else m.group().translate(_MIRROR) for m in _KITTY_RUN.finditer(letters)]
    return "".join(reversed(parts))


def _reverse(text: str) -> str:
    """Right-to-left run in drawing order, with paired punctuation mirrored."""
    return text[::-1].translate(_MIRROR)


def visual_order(words: list[str], mode: str = "visual") -> list[VisualToken]:
    """
    Words of one line in drawing order for terminal `mode` (see `terminal_mode`).

    Digits and punctuation continue the run they are in: an Arabic phrase stays one run.
    """
    base = _direction(" ".join(words)) or "ltr"
    runs: list[list[tuple[int, str, str]]] = []
    for idx, word in enumerate(words):
        direction = _direction(word) or (runs[-1][0][2] if runs else base)
        if runs and runs[-1][0][2] == direction:
            runs[-1].append((idx, word, direction))
        else:
            runs.append([(idx, word, direction)])
    if base == "rtl":
        runs.reverse()
    ordered = [item for run in runs for item in (reversed(run) if run[0][2] == "rtl" else run)]
    if mode == "kitty":
        return [
            VisualToken(idx, _kitty_word(word) if direction == "rtl" else word, direction == "rtl")
            for idx, word, direction in ordered
        ]
    return [
        VisualToken(idx, _token_text(word, direction), direction == "rtl") for idx, word, direction in ordered
    ]


def _token_text(word: str, direction: str) -> str:
    """A word's glyphs; punctuation-only tokens inside a right-to-left run are mirrored too."""
    if direction == "rtl" and _direction(word) is None:
        return _reverse(word)
    return visual_word(word)


def visual_line(text: str, mode: str = "visual") -> str:
    """A whole line ready to print in a terminal of the given `mode`."""
    if mode == "off" or not has_rtl(text):
        return text
    return " ".join(token.text for token in visual_order(_TOKEN.findall(text), mode))

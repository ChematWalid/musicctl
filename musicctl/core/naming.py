"""Filename sanitising and Unicode-safe matching keys."""

from __future__ import annotations

import re

AUDIO_EXTENSIONS = frozenset({".mp3", ".opus", ".flac", ".m4a", ".ogg", ".wav"})
_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def normalize_key(text: str) -> str:
    """Casefolded alphanumerics only; keeps non-Latin letters (Arabic, Japanese, Cyrillic...)."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def sanitize_filename(name: str, fallback: str = "Unknown") -> str:
    """Replace filesystem-unsafe characters with `_` and trim dots/spaces."""
    cleaned = _UNSAFE_CHARS.sub("_", name).strip(" .")
    return cleaned or fallback

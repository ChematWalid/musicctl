"""Which pictures Tarab takes: of a kind that everything can show, and not too large."""

from __future__ import annotations

MAX_IMAGE_BYTES = 20 * 1024**2
SUFFIXES = (".jpg", ".png", ".webp")


def image_suffix(data: bytes) -> str:
    """`.jpg`, `.png` or `.webp` by the first bytes ("" for anything else)."""
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    return ".webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""

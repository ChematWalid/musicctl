"""Which pictures Tarab takes, and what their first bytes say of them: nothing is decoded here."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass

MAX_IMAGE_BYTES = 20 * 1024**2
MAX_SIDE = 4096
"""The most pixels along one side that the GUI draws (`LARGEST_SIDE` in `gui/src/state/picture.rs`)."""
SUFFIXES = (".jpg", ".png", ".webp")

UPRIGHT = 1
ORIENTATION_TAG = 0x0112
EXIF, EXIF_HEAD = 0xE1, b"Exif\0\0"
SIZES = {*range(0xC0, 0xD0)} - {0xC4, 0xC8, 0xCC}
"""The JPEG segments that begin with the height and width."""
SCAN = 0xDA
"""The JPEG segment after which only the picture comes."""


@dataclass(frozen=True)
class Shape:
    """
    How a picture is stored.

    Attributes:
        orientation: What EXIF says: `UPRIGHT`, or 2 to 8 for one that has to be turned or mirrored to be seen.
    """

    width: int
    height: int
    orientation: int = UPRIGHT


def image_suffix(data: bytes) -> str:
    """`.jpg`, `.png` or `.webp` by the first bytes ("" for anything else)."""
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    return ".webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""


def shape_of(data: bytes) -> Shape | None:
    """
    The shape of a JPEG, PNG or WebP; None for anything else, and for one that is cut off or has no pixels.

    shortcut: only a JPEG is looked at for its orientation, as that is what cameras write.
    """
    read = {".jpg": _jpeg, ".png": _png, ".webp": _webp}.get(image_suffix(data))
    try:
        shape = read(data) if read else None
    except (struct.error, IndexError):
        return None
    return shape if shape and shape.width and shape.height else None


def _png(data: bytes) -> Shape:
    return Shape(*struct.unpack_from(">II", data, 16))


def _webp(data: bytes) -> Shape | None:
    """Of each of its three kinds."""
    kind = data[12:16]
    if kind == b"VP8X":
        width, height = (int.from_bytes(data[at : at + 3], "little") + 1 for at in (24, 27))
        return Shape(width, height) if len(data) >= 30 else None
    if kind == b"VP8L":
        [bits] = struct.unpack_from("<I", data, 21)
        return Shape((bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1)
    if kind == b"VP8 ":
        width, height = struct.unpack_from("<HH", data, 26)
        return Shape(width & 0x3FFF, height & 0x3FFF)
    return None


def _jpeg(data: bytes) -> Shape | None:
    orientation = UPRIGHT
    for marker, body in _segments(data):
        if marker == EXIF and body.startswith(EXIF_HEAD):
            orientation = _orientation(body[len(EXIF_HEAD) :])
        elif marker in SIZES:
            height, width = struct.unpack_from(">HH", body, 1)
            return Shape(width, height, orientation)
    return None


def _segments(data: bytes) -> Iterator[tuple[int, bytes]]:
    """The marker and the content of each part of a JPEG before the picture itself."""
    at = 2
    while data[at] == 0xFF:
        while data[at] == 0xFF:
            at += 1
        marker = data[at]
        if marker == SCAN:
            return
        [length] = struct.unpack_from(">H", data, at + 1)
        yield marker, data[at + 3 : at + 1 + length]
        at += 1 + length


def _orientation(tiff: bytes) -> int:
    """What EXIF says; a damaged one says nothing."""
    order = "<" if tiff[:2] == b"II" else ">"
    try:
        [start] = struct.unpack_from(f"{order}I", tiff, 4)
        [count] = struct.unpack_from(f"{order}H", tiff, start)
        for entry in range(start + 2, start + 2 + 12 * count, 12):
            tag, _kind, _count, value = struct.unpack_from(f"{order}HHIH", tiff, entry)
            if tag == ORIENTATION_TAG:
                return value if UPRIGHT <= value <= 8 else UPRIGHT
    except struct.error:
        return UPRIGHT
    return UPRIGHT

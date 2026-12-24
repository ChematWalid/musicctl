"""Songs and covers. A song goes out as it is, whatever format was asked for."""

from __future__ import annotations

from ..services.covers import covers
from .asked import Asked
from .attachment import Attachment, attach
from .refusal import NOT_FOUND, Refusal
from .shapes import kind_of


def song(asked: Asked) -> Attachment:
    """`stream` and `download`"""
    filename = asked.library.now().song(asked.params.need("id")).filename
    return attach(asked.library.app.cfg.tracks_dir, filename, kind_of(filename))


def cover(asked: Asked) -> Attachment:
    """
    `getCoverArt`, of anything that has an id.

    shortcut: always the whole picture, never the `size` that was asked for; until covers are too much for a phone.
    """
    filename = asked.library.now().picture_of(asked.params.need("id"))
    [picture] = covers(asked.library.app.cfg, [filename]) if filename else [None]
    if picture is None:
        raise Refusal(NOT_FOUND, "There is no cover.")
    return attach(picture.parent, picture.name, kind_of(picture.name))

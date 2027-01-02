"""Songs and covers. A song goes out as it is, whatever format was asked for."""

from __future__ import annotations

from ..core.naming import AUDIO_EXTENSIONS
from ..core.pictures import SUFFIXES
from ..services.covers import covers
from .asked import Asked
from .attachment import Attachment, attach
from .refusal import NOT_FOUND, Refusal
from .shapes import kind_of


def attached(asked: Asked, filename: str) -> Attachment:
    """The file of a song that the library lists. Raises `Refusal` when it is something else by now."""
    return attach(asked.library.app.cfg.tracks_dir / filename, AUDIO_EXTENSIONS, kind_of(filename))


def song(asked: Asked) -> Attachment:
    """`stream` and `download`"""
    return attached(asked, asked.library.now().song(asked.params.need("id")).filename)


def cover(asked: Asked) -> Attachment:
    """
    `getCoverArt`, of anything that has an id.

    shortcut: always the whole picture, never the `size` that was asked for; until covers are too much for a phone.
    """
    ident, catalogue = asked.params.need("id"), asked.library.now()
    if own := catalogue.own_cover(ident):
        return attach(own, SUFFIXES, kind_of(own.name))
    filename = catalogue.picture_of(ident)
    if filename:
        attached(asked, filename)
        [picture] = covers(asked.library.app.cfg, [filename])
        if picture is not None:
            return attach(picture, SUFFIXES, kind_of(picture.name))
    raise Refusal(NOT_FOUND, "There is no cover.")

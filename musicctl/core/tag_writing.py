"""
Writing tags into audio files; the "added" time stays.

Whoever changes a song of the library gives a copy of it (`core/rewriting.py`): a write that is cut off destroys it.
"""

from __future__ import annotations

import base64
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import mutagen
from mutagen import MutagenError
from mutagen.easyid3 import EasyID3
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, TXXX, ID3NoHeaderError
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggopus import OggOpus
from mutagen.wave import WAVE

from ..errors import MusicctlError
from .copying import PART
from .fsutil import keep_added_time

GAIN, PEAK, OPUS_GAIN = "REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK", "R128_TRACK_GAIN"
MP4_PREFIX = "----:com.apple.iTunes:"
REPLAYGAIN_LUFS = -18.0
OPUS_LUFS = -23.0


def open_tags(path: Path, easy: bool = False) -> Any:
    """
    The tags of `path`, ready to edit (and `save(path)`); `easy` uses names like "title".

    MP3 tags are opened without the audio, which works even for files mutagen cannot parse. It may be an unfinished
    copy, whose name ends with `PART`.

    Raises:
        MusicctlError: If the file cannot be read or its format has no standard tags.
    """
    try:
        if path.name.lower().removesuffix(PART).endswith(".mp3"):
            kind: Any = EasyID3 if easy else ID3
            try:
                return kind(path)
            except ID3NoHeaderError:
                return kind()
        audio = mutagen.File(path, easy=easy)
        if audio is None or isinstance(audio, WAVE):
            raise MusicctlError(f"Unsupported audio file: {path.name}")
        if audio.tags is None:
            audio.add_tags()
        return audio
    except (MutagenError, OSError) as exc:
        raise MusicctlError(f"Cannot read the tags of {path.name}: {exc}") from exc


@contextmanager
def _editing(path: Path, easy: bool = False) -> Iterator[Any]:
    """Open the tags of `path`, then save them in place."""
    tags = open_tags(path, easy)
    yield tags
    try:
        with keep_added_time(path):
            tags.save(path)
    except (MutagenError, OSError) as exc:
        raise MusicctlError(f"Cannot write tags to {path.name}: {exc}") from exc


def write_fields(path: Path, fields: dict[str, list[str]]) -> None:
    """Set the given fields ("title", "artist", "album", "date", "genre"), or remove them; every other tag stays."""
    with _editing(path, easy=True) as tags:
        for name, values in fields.items():
            if values:
                tags[name] = values
            elif name in tags:
                del tags[name]


def write_cover(path: Path, image: bytes) -> None:
    """Embed a JPEG or PNG as front cover, in place of the pictures that are there."""
    png = image.startswith(b"\x89PNG\r\n\x1a\n")
    if not png and not image.startswith(b"\xff\xd8\xff"):
        raise MusicctlError("The cover art is neither JPEG nor PNG")
    mime = "image/png" if png else "image/jpeg"
    with _editing(path) as tags:
        if isinstance(tags, ID3):
            tags.delall("APIC")
            tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=image))
        elif isinstance(tags, MP4):
            tags["covr"] = [MP4Cover(image, MP4Cover.FORMAT_PNG if png else MP4Cover.FORMAT_JPEG)]
        else:
            picture = Picture()
            picture.type, picture.mime, picture.data = 3, mime, image
            if isinstance(tags, FLAC):
                tags.clear_pictures()
                tags.add_picture(picture)
            else:
                tags["metadata_block_picture"] = [base64.b64encode(picture.write()).decode("ascii")]


def _gain_keys(tags: Any) -> list[str]:
    """Keys of the track gain in `tags`, whatever their letter case."""
    wanted = OPUS_GAIN if isinstance(tags, OggOpus) else GAIN
    return [k for k in tags.keys() if k.rpartition(":")[2].upper() == wanted]  # noqa: SIM118


def has_gain(path: Path) -> bool:
    """Whether `path` already has the track gain its format uses."""
    return bool(_gain_keys(open_tags(path)))


def write_gain(path: Path, loudness: float, peak: float) -> None:
    """
    Store the ReplayGain 2 track gain and peak for `loudness` (LUFS) and `peak` (1.0 = full scale).

    Opus has it in 1/256 dB relative to -23 LUFS, and no peak (RFC 7845).
    """
    gain = f"{REPLAYGAIN_LUFS - loudness:.2f} dB"
    with _editing(path) as tags:
        for key in _gain_keys(tags):
            del tags[key]
        if isinstance(tags, OggOpus):
            tags[OPUS_GAIN] = str(max(-32768, min(32767, round((OPUS_LUFS - loudness) * 256))))
            return
        for name, value in ((GAIN, gain), (PEAK, f"{peak:.6f}")):
            if isinstance(tags, ID3):
                for key in [k for k in tags if k.upper() == f"TXXX:{name}"]:
                    del tags[key]
                tags.add(TXXX(encoding=3, desc=name, text=[value]))
            elif isinstance(tags, MP4):
                tags[MP4_PREFIX + name.lower()] = [MP4FreeForm(value.encode())]
            else:
                tags[name] = value

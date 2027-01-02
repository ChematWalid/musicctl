"""Lyrics stored with an audio file: embedded tags (USLT/SYLT) and a `.lrc` sidecar."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from mutagen import MutagenError
from mutagen.id3 import ID3

from ..core.fsutil import atomic_write_text
from ..core.rewriting import rewriting
from ..errors import TarabError
from ..platform import former
from ..platform.reading import read_if_there
from . import embedded as tags_of
from .lrc import LyricLine, is_synced, parse, render
from .words import WordLine, estimate, parse_enhanced, render_enhanced

log = logging.getLogger("tarab")

Kind = Literal["synced", "plain", "none"]
MACHINE_TAG = "[by:Tarab speech-to-text, machine-generated]"
MACHINE_TAGS = (MACHINE_TAG, f"[by:{former.NAME} speech-to-text, machine-generated]")
"""The first line of a transcribed `.lrc`."""


@dataclass(frozen=True)
class FileLyrics:
    """What a file has.

    Attributes:
        lines: Timed lines (empty when not synced).
        plain: Untimed text when no timing is available.
        uslt_synced: Whether the USLT tag itself carries LRC timestamps (what cliamp reads).
        machine: Whether speech-to-text wrote them (`lyrics transcribe`).
    """

    lines: list[LyricLine]
    plain: str = ""
    uslt_synced: bool = False
    machine: bool = False

    @property
    def kind(self) -> Kind:
        """`synced`, `plain` or `none`."""
        return "synced" if self.lines else ("plain" if self.plain.strip() else "none")


def sidecar(path: Path) -> Path:
    """The `.lrc` file next to `path`."""
    return path.with_suffix(".lrc")


def _id3(path: Path) -> ID3 | None:
    """None also for a tag of an unknown version, or in a truncated file."""
    if path.suffix.lower() != ".mp3":
        return None
    try:
        return ID3(path)
    except MutagenError as exc:
        log.debug("No readable ID3 tag in %s: %s", path.name, exc)
        return None


def _read_sidecar(path: Path) -> str | None:
    return read_if_there(path, "replace")


def read(path: Path, read_lrc: Callable[[Path], str | None] = _read_sidecar) -> FileLyrics:
    """
    Best lyrics for `path`: LRC in USLT, then the `.lrc` sidecar, then SYLT or the tags of another format, then
    any of them without times.

    `read_lrc` gives the text of the sidecar, None without one.
    """
    tags = _id3(path)
    uslt = next((str(f.text) for k, f in tags.items() if k.startswith("USLT")), "") if tags else ""
    if is_synced(uslt):
        return FileLyrics(parse(uslt), uslt_synced=True)
    beside = read_lrc(sidecar(path)) or ""
    if is_synced(beside):
        return FileLyrics(parse(beside), machine=any(tag in beside for tag in MACHINE_TAGS))
    sylt = next((f for k, f in tags.items() if k.startswith("SYLT")), None) if tags else None
    if sylt is not None and sylt.format == 2 and sylt.text:
        return FileLyrics(decode_sylt([(str(text), int(ms)) for text, ms in sylt.text]))
    texts = [text for _name, text in tags_of.embedded(path)] if path.suffix.lower() != ".mp3" else [uslt]
    timed = next((text for text in texts if is_synced(text)), "")
    return FileLyrics(parse(timed), plain=next((text for text in (*texts, beside) if text.strip()), ""))


def decode_sylt(items: list[tuple[str, int]]) -> list[LyricLine]:
    """
    SYLT millisecond stamps, repairing spotDL's encoding (`seconds * 1000 + hundredths`, so
    00:06.46 is stored as 6046): when every value ends in 00-99 the frame is decoded that way.
    """
    spotdl_style = len(items) > 2 and all(ms % 1000 < 100 for _text, ms in items)
    lines = []
    for text, ms in items:
        real = (ms // 1000) * 1000 + (ms % 1000) * 10 if spotdl_style else ms
        lines.append(LyricLine(real, text.strip()))
    return sorted(lines, key=lambda line: line.ms)


def write(path: Path, lines: list[LyricLine], playlists: Path) -> None:
    """
    Embed timed lyrics (LRC text in USLT for players like cliamp, plus SYLT) and write the `.lrc`.

    `playlists` has the folders with links to the song.
    """
    atomic_write_text(sidecar(path), render(lines))
    _write_tags(path, lines, playlists)


def embed(path: Path, playlists: Path) -> None:
    """
    Put the timed lines that `read` finds where players like cliamp read them. A `.lrc` that is there stays as it is.

    Raises:
        TarabError: If the `.lrc` is in another encoding than UTF-8: its letters would be lost in the tag.
    """
    lines, lrc = read(path).lines, sidecar(path)
    try:
        there = read_if_there(lrc) is not None
    except UnicodeDecodeError as exc:
        raise TarabError(f"{lrc.name} is not in UTF-8. Save it as UTF-8 in a text editor.") from exc
    if not there:
        atomic_write_text(lrc, render(lines))
    _write_tags(path, lines, playlists)


def _write_tags(path: Path, lines: list[LyricLine], playlists: Path) -> None:
    text = render(lines)
    if path.suffix.lower() != ".mp3":
        return
    with rewriting(path, playlists) as copy:
        tags_of.embed_frames(copy, (tags_of.text_frame(text), tags_of.timed_frame(lines)))


def words_path(path: Path) -> Path:
    """The `<track>.words.lrc` sidecar holding word-timed (enhanced) LRC."""
    return path.with_name(f"{path.stem}.words.lrc")


def read_words(path: Path) -> list[WordLine]:
    """Word timing from the sidecar, else estimated from the line timing (empty without timed lyrics)."""
    sidecar_words = words_path(path)
    if (text := read_if_there(sidecar_words, "replace")) is not None:
        lines = parse_enhanced(text)
        if lines:
            return lines
    return estimate(read(path).lines)


def write_words(path: Path, lines: list[WordLine]) -> None:
    """Store measured word timing next to the track."""
    atomic_write_text(words_path(path), render_enhanced(lines))

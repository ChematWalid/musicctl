"""Changing the lyrics of a song because somebody asked for it, wherever they are from, and taking that back."""

from __future__ import annotations

from base64 import b64decode, b64encode
from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_bytes
from ..core.rewriting import rewriting
from ..errors import TarabError, UsageError
from ..platform.files import read_bytes
from ..platform.files import remove as delete
from .embedded import Embedded, embed, embedded, packed, text_frame, timed_frame, with_text
from .files import read, read_words, sidecar, words_path
from .lrc import LyricLine, render
from .origins import EDITED, REMOVED, Origins, Saved
from .told import Line, checked
from .words import Word, WordLine, render_enhanced


def edit(cfg: MusicConfig, song: Path, lines: list[Line], dry_run: bool = False) -> None:
    """Make `lines` the lyrics of `song`. Raises `UsageError` for what cannot be saved."""
    wanted = checked(lines, read_words(song))
    _replace(cfg, song, _edited(song, wanted), dry_run)


def remove(cfg: MusicConfig, song: Path, dry_run: bool = False) -> None:
    """Remove all lyrics of `song`, which stays as it is. Raises `UsageError` if it has none."""
    if read(song).kind == "none" and not words_path(song).is_file():
        raise UsageError(f"'{song.name}' has no lyrics.")
    _replace(cfg, song, Saved(REMOVED, None, None, []), dry_run)


def write_down(cfg: MusicConfig, song: Path, text: str) -> None:
    """Put what was heard in `song` into its `.lrc`. Its tags and the times of its words stay."""
    _replace(cfg, song, Saved("", _packed(text), _kept(words_path(song)), embedded(song)), dry_run=False)


def undo(cfg: MusicConfig, song: Path, dry_run: bool = False) -> None:
    """
    Take back the last edit or removal of the lyrics of `song`, or that they were written down by listening.

    A second time does it again.

    What came since is not lost either: it is what the second time brings back.
    """
    noted = Origins(cfg.state_dir).songs.get(song.name)
    if noted is None or noted.before is None:
        raise UsageError(
            f"The lyrics of '{song.name}' were neither edited nor removed, nor written down by listening."
        )
    _replace(cfg, song, noted.before, dry_run)


def _edited(song: Path, lines: list[Line]) -> Saved:
    text = "\n".join(line.text for line in lines) + "\n"
    frames = [text_frame(text)]
    words = None
    if lines[0].ms is not None:
        plain = [LyricLine(line.ms or 0, line.text) for line in lines]
        text = render(plain)
        frames = [text_frame(text), timed_frame(plain)]
        words = _words(lines)
    tags = packed(frames) if song.suffix.lower() == ".mp3" else with_text(embedded(song), text)
    return Saved(EDITED, _packed(text), words and _packed(words), tags)


def _words(lines: list[Line]) -> str | None:
    """The `.words.lrc`. A line whose words have no times is one word in it: without it, the line would be missing."""
    if not any(line.words for line in lines):
        return None
    return render_enhanced(
        [WordLine(line.ms or 0, 0, line.words or (Word(line.ms or 0, line.text),)) for line in lines]
    )


def _replace(cfg: MusicConfig, song: Path, wanted: Saved, dry_run: bool) -> None:
    """
    Make `wanted` all lyrics of `song`, and keep those that it has now for `undo`.

    They are noted first, so that whatever breaks off afterwards can be taken back.
    """
    origins = Origins(cfg.state_dir)
    now = Saved(
        origins.noted(song.name),
        _kept(sidecar(song)),
        _kept(words_path(song)),
        embedded(song),
    )
    if dry_run:
        return
    earlier = origins.songs.get(song.name)
    origins.note(song.name, wanted.origin, now)
    try:
        _write_tags(cfg, song, now.tags, wanted.tags)
    except TarabError:
        if embedded(song) == now.tags:
            origins.songs.pop(song.name)
            origins.songs |= {song.name: earlier} if earlier else {}
            origins.save()
        raise
    _write(sidecar(song), wanted.beside)
    _write(words_path(song), wanted.words)


def _write_tags(cfg: MusicConfig, song: Path, now: Embedded, wanted: Embedded) -> None:
    if now != wanted:
        with rewriting(song, cfg.playlists_dir) as copy:
            embed(copy, wanted)


def _packed(text: str) -> str:
    return b64encode(text.encode()).decode()


def _kept(path: Path) -> str | None:
    try:
        return b64encode(read_bytes(path)).decode()
    except FileNotFoundError:
        return None


def _write(path: Path, packed_bytes: str | None) -> None:
    if packed_bytes is None:
        delete(path, missing_ok=True)
    else:
        atomic_write_bytes(path, b64decode(packed_bytes), lasting=True)

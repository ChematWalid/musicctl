"""`tarab lyrics read`, `edit` and `remove`: the lyrics that a song has, wherever they are from."""

from __future__ import annotations

import sys
from pathlib import Path

from ..errors import UsageError
from ..lyrics.by_hand import edit, remove
from ..lyrics.files import read_words
from ..lyrics.fix import state_of
from ..lyrics.origins import SPEECH, Origins, in_words
from ..lyrics.told import Line, as_text, from_edited, from_json, from_lrc, lines_of
from ..platform.reading import read_text
from .base import Context

STDIN = "-"


def _only(songs: list[Path]) -> Path:
    if len(songs) != 1:
        raise UsageError("Name one song.")
    return songs[0]


def read_song(ctx: Context, songs: list[Path]) -> int:
    """Execute `lyrics read`."""
    song = _only(songs)
    origins, lines = Origins(ctx.cfg.state_dir), lines_of(song)
    origin, noted = origins.of(song), origins.songs.get(song.name)
    data = {
        "file": song.name,
        "state": state_of(song),
        "origin": origin,
        "origin_in_words": in_words(origin),
        "can_transcribe_again": origin == SPEECH,
        "can_undo": bool(noted and noted.before),
        "text": as_text(lines),
        "text_with_words": as_text(lines, with_words=True) if any(line["words"] for line in lines) else "",
        "lines": lines,
    }
    texts = [line["text"] for line in lines]
    ctx.out.emit(data, "\n".join([f"{song.stem}: {in_words(origin)}", *([""] if texts else []), *texts]))
    return 0


def _given(ctx: Context, song: Path) -> list[Line]:
    """The lyrics that came with the command."""
    text, lines, source = ctx.args.text, ctx.args.lines, ctx.args.from_file
    if [text, lines, source].count(None) != 2:
        raise UsageError(
            "`lyrics edit` takes the new lyrics from one of --from FILE, --text TEXT and --lines JSON."
        )
    if text is not None:
        return from_edited(text, read_words(song))
    if lines is not None:
        return from_json(lines)
    try:
        return from_lrc(sys.stdin.read() if source == STDIN else read_text(Path(source).expanduser()))
    except FileNotFoundError as exc:
        raise UsageError(f"There is no file {source}.") from exc
    except UnicodeDecodeError as exc:
        raise UsageError(f"{source} is not in UTF-8. Save it as UTF-8 in a text editor.") from exc


def edit_song(ctx: Context, songs: list[Path]) -> int:
    """Execute `lyrics edit`."""
    song = _only(songs)
    lines = _given(ctx, song)
    with ctx.changing():
        edit(ctx.cfg, song, lines, ctx.dry_run)
    verb = "Would save" if ctx.dry_run else "Saved"
    ctx.out.emit(
        {"file": song.name, "lines": len(lines)}, f"{verb} the lyrics of '{song.stem}'.{_way_back(song)}"
    )
    return 0


def remove_songs(ctx: Context, songs: list[Path]) -> int:
    """Execute `lyrics remove`. When one of the songs has no lyrics, nothing is removed."""
    if not songs:
        raise UsageError("Name the songs whose lyrics are to go.")
    with ctx.changing():
        for only_look in (True, ctx.dry_run):
            for song in songs:
                remove(ctx.cfg, song, only_look)
    verb = "Would remove" if ctx.dry_run else "Removed"
    lines = [f"{verb} the lyrics of '{song.stem}'.{_way_back(song)}" for song in songs]
    ctx.out.emit({"removed": [song.name for song in songs]}, "\n".join(lines))
    return 0


def _way_back(song: Path) -> str:
    return f' To take that back: tarab undo --lyrics "{song.name}"'


BY_HAND = {"read": read_song, "edit": edit_song, "remove": remove_songs}

"""`musicctl home`: what to put on now."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from dataclasses import asdict
from typing import Any

from ..core.playlist_info import PlaylistInfo
from ..query.text import track_table
from ..services.home import Home, Kind, Section, greeting, sections
from ..smart.context import Candidate
from ..ui.plural import count
from .base import CommandSpec, Context, register

ALLOW = "Songs you do not have yet, found by telling YouTube Music what you play and like: "
ALLOW += "`musicctl config set recommend.suggestions true` allows it, `false` hides this."
FIND = "`musicctl recommend --refresh-cache` finds some."
MAKE = "Today's is not made yet: `musicctl recommend --daily` downloads it."


def _rows(section: Section, home: Home) -> list[dict[str, Any]]:
    songs = [item for item in section.items if isinstance(item, Candidate)]
    if songs:
        return track_table(songs, home.ctx.liked, with_plays=True)[0]
    return [asdict(item) if isinstance(item, PlaylistInfo) else dict(item) for item in _others(section)]


def _others(section: Section) -> list[PlaylistInfo | dict[str, Any]]:
    return [item for item in section.items if not isinstance(item, Candidate)]


def _resume(row: dict[str, Any]) -> str:
    return f"{row['title']}: {row['label']}, {row['left']} of {count(row['tracks'], 'song')} left"


LINES: dict[Kind, Callable[[dict[str, Any]], str]] = {
    "continue": _resume,
    "days": lambda row: f"{row['name']} ({count(row['tracks'], 'song')})",
    "playlists": lambda row: f"{row['name']} ({count(row['tracks'], 'song')})",
    "songs": lambda row: str(row["label"]),
    "albums": lambda row: f"{row['artist']} - {row['name']}",
    "recommendations": lambda row: f"{row['artist']} - {row['title']}  ({row['url']})",
}
"""How a row of each kind is written for people."""

HINTS: dict[Kind, str] = {
    "recommendations": FIND,
    "days": MAKE,
    "continue": "`musicctl play --resume` goes on.",
}


def _text(section: Section, rows: Sequence[dict[str, Any]]) -> str:
    reason = f" ({section.reason})" if section.reason else ""
    lines = [f"  {LINES[section.kind](row)}" for row in rows if section.kind in LINES]
    if section.asks:
        lines.append(f"  {ALLOW}")
    elif section.kind == "continue" or not rows:
        lines.append(f"  {HINTS[section.kind]}")
    return "\n".join([f"{section.title}{reason}", *lines])


def run(ctx: Context) -> int:
    """Execute `home`."""
    bar = ctx.steps()
    home = Home(ctx.app, bar)
    found = [(section, _rows(section, home)) for section in sections(home)]
    bar.finish("Library read")
    shown = [
        {
            "id": section.id,
            "title": section.title,
            "kind": section.kind,
            "items": rows,
            "reason": section.reason,
            "made": section.made,
            "asks": section.asks,
        }
        for section, rows in found
    ]
    plays = len(home.ctx.history(home.history))
    text = [_text(section, rows) for section, rows in found]
    if not home.songs:
        text = ["There is no music yet. Add some: `musicctl library add FOLDER`, or `musicctl setup`."]
    elif not plays:
        text.append("No plays are recorded yet: `musicctl watch` notes what you listen to.")
    hello = greeting(home.ctx.now.astimezone())
    facts = {"greeting": hello, "sections": shown, "songs": len(home.songs), "plays": plays}
    ctx.out.emit(facts, "\n\n".join([hello, *text]))
    home.ctx.save()
    return 0


def _nothing(p: argparse.ArgumentParser) -> None:
    """It has no arguments."""


COMMAND = register(CommandSpec("home", "What to put on now", _nothing, run, mutates=False))

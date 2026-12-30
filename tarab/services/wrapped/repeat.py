"""The song on repeat."""

from __future__ import annotations

from ...history.cliamp import NAME as CLIAMP
from .base import Chapter, Review, day_text, ranked, tally

MIN_PLAYS = 3


def chapter(review: Review) -> Chapter | None:
    """The song that was played most often on one day, as far as the players tell."""
    found = ranked(tally(review.listens, lambda x: ((x.day, x.song.key),)))
    if not found or found[0][1].plays < MIN_PLAYS:
        return None
    (day, _), it = found[0]
    song = it.listens[0].song
    on_day = any(x.player == CLIAMP for x in review.listens if x.day == day)
    unsure = any(x.player == CLIAMP for x in review.listens)
    times = f"at least {it.plays}" if on_day else str(it.plays)
    return Chapter(
        "On repeat",
        f"You played {song} {times} times on {day_text(day)}.",
        {
            "artist": song.artist,
            "title": song.title,
            "file": song.file,
            "plays": it.plays,
            "day": day.isoformat(),
            "at_least": on_day,
        },
        [song.file] if song.file else [],
        "cliamp remembers only the last play of a song, so there may have been more, or another song."
        if unsure
        else "",
    )

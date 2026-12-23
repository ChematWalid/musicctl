"""When the music is from."""

from __future__ import annotations

from collections import Counter

from .base import FEW_PLAYS, Chapter, Review, cover_of, files_of, tally

FORMATIVE_AGE = 18
"""People stay fondest of the music that was new when they were about this old."""
SPAN = 5


def _span(years: Counter[int]) -> int:
    """The first of the `SPAN` years in a row that were played most."""
    return max(sorted(years), key=lambda first: sum(years[first + i] for i in range(SPAN)))


def chapter(review: Review) -> Chapter | None:
    """Plays by decade of release, and a "listening age" that is only for fun."""
    dated = [x for x in review.listens if x.song.year]
    if len(dated) < FEW_PLAYS:
        return None
    decades = tally(dated, lambda x: (x.song.year // 10 * 10,))
    rows = [
        {"decade": decade, "file": cover_of(it.listens), "plays": it.plays, "seconds": it.seconds}
        for decade, it in sorted(decades.items())
    ]
    best = max(rows, key=lambda row: (row["plays"], row["seconds"]))
    first = _span(Counter(x.song.year for x in dated))
    age = max(FORMATIVE_AGE, review.year - (first + SPAN // 2) + FORMATIVE_AGE)
    note = (
        f"Your listening age is for fun: how old you would be if the music from {first} to {first + SPAN - 1}"
    )
    unknown = len(review.listens) - len(dated)
    return Chapter(
        "Through the decades",
        f"Most of your music is from the {best['decade']}s. Your listening age: {age}.",
        {"decades": rows, "age": age, "from": first, "to": first + SPAN - 1},
        files_of([best]),
        f"{note} was new when you were {FORMATIVE_AGE}."
        + (f" The year of {unknown} of {len(review.listens)} plays is not known." if unknown else ""),
    )

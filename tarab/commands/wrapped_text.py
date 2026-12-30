"""The review of a year as text for the terminal."""

from __future__ import annotations

from calendar import day_abbr, month_abbr, month_name
from collections.abc import Callable, Sequence
from datetime import date, datetime
from typing import Any

from ..actions import with_command
from ..ui.plural import count, long_time

SHOWN = 5
BARS = "▁▂▃▄▅▆▇█"
BAR_WIDTH = 24
INDENT = "  "

type Data = dict[str, Any]


def _name(row: Data) -> str:
    """Of a song, an album, or anything with a name."""
    return " - ".join(filter(None, (row.get("artist"), row.get("title") or row.get("name"))))


def _amount(row: Data) -> str:
    plays = count(row["plays"], "play")
    return f"{plays}, {long_time(row['seconds'])}" if row["seconds"] else plays


def _table(rows: Sequence[Data], more: Callable[[Data], str] = lambda row: "") -> list[str]:
    shown = rows[:SHOWN]
    width = max((len(_name(row)) for row in shown), default=0)
    return [f"{i}. {_name(row):<{width}}  {_amount(row)}{more(row)}" for i, row in enumerate(shown, start=1)]


def _top(data: Data) -> list[str]:
    return _table(data.get("top", []))


def _bar(value: int, most: int) -> str:
    return "█" * max(1, round(BAR_WIDTH * value / most)) if value else ""


def _spark(values: Sequence[int]) -> str:
    """One sign for each value, higher for more."""
    most = max(values) or 1
    return "".join(BARS[round(value / most * (len(BARS) - 1))] if value else " " for value in values)


def _day(text: str) -> str:
    day = datetime.fromisoformat(text).date()
    return f"{day.day} {month_abbr[day.month]} {day.year}"


def _time(data: Data) -> list[str]:
    before = data["before"]
    return [f"The same time in {before['year']}: {_amount(before)}"] if before else []


def _artists(data: Data) -> list[str]:
    return _table(
        data["top"],
        lambda row: f", most in {month_name[row['month']]}, first on {_day(row['first_played'])}",
    )


def _discoveries(data: Data) -> list[str]:
    share = f"{data['share_of_songs']:.0%} of the songs and {data['share_of_artists']:.0%} of the artists"
    return [f"{share} were new.", *_table(data["artists"]), "Songs:", *_table(data["songs"])]


def _loyal(data: Data) -> list[str]:
    back = [
        f"{row['name']}: back on {_day(row['back_on'])} after {row['silent_days']} days"
        for row in data["comebacks"]
    ]
    return [*_table(data["always"]), *(["Comebacks:", *back] if back else [])]


def _clock(data: Data) -> list[str]:
    weekdays = "  ".join(f"{name} {_spark(data['weekdays'])[i]}" for i, name in enumerate(day_abbr))
    return [f"{_spark(data['hours'])}", "0     6     12    18", weekdays]


def _months(data: Data) -> list[str]:
    most = max(row["plays"] for row in data["months"])
    return [
        f"{month_abbr[row['month']]}  {_bar(row['plays'], most):<{BAR_WIDTH}}  {_name(row['song'])}"
        for row in data["months"]
    ]


def _decades(data: Data) -> list[str]:
    most = max(row["plays"] for row in data["decades"])
    return [
        f"{row['decade']}s  {_bar(row['plays'], most):<{BAR_WIDTH}}  {count(row['plays'], 'play')}"
        for row in data["decades"]
    ]


DETAILS: dict[str, Callable[[Data], list[str]]] = {
    "time": _time,
    "artists": _artists,
    "discoveries": _discoveries,
    "loyal": _loyal,
    "clock": _clock,
    "months": _months,
    "decades": _decades,
}
"""What is below the headline of a chapter; for others it is `top`, if they have that."""


def _chapter(chapter: Data, said: str) -> str:
    """`said` is what is above all chapters already."""
    details = DETAILS.get(chapter["id"], _top)(chapter["data"])
    left = chapter["note"].replace(said, "").strip()
    note = [f"({left})"] if left else []
    lines = [chapter["headline"], *details, *note]
    return "\n".join([chapter["title"].upper(), *(f"{INDENT}{line}" for line in lines)])


def text_of(review: Data) -> str:
    """The whole review."""
    if not review["first"]:
        return with_command(review["note"], review["action"])
    until = "" if review["complete"] else f", until {_day(date.today().isoformat())}"
    title = f"Your year in music: {review['year']}{until}"
    head = "\n".join(filter(None, (title, review["note"])))
    return "\n\n".join([head, *(_chapter(chapter, review["note"]) for chapter in review["chapters"])])

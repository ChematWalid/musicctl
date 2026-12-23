"""Names made of a moment, for what is kept in the order in which it was made."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta

FORMAT = "%Y%m%dT%H%M%S%fZ"


def moment(stamp: str) -> datetime:
    """When it was made. Raises `ValueError` for a text that is no stamp."""
    return datetime.strptime(stamp, FORMAT).replace(tzinfo=UTC)


def _moments(names: Iterable[str]) -> Iterator[datetime]:
    for name in names:
        try:
            yield moment(name)
        except ValueError:
            continue


def after(stamp: str) -> str:
    """The next one that there can be."""
    return (moment(stamp) + timedelta(microseconds=1)).strftime(FORMAT)


def new_stamp(taken: Iterable[str]) -> str:
    """
    One of now, but always later than those in `taken`.

    The clock may stand still between two calls, as that of Windows does, or have been set back.
    """
    now, newest = datetime.now(UTC).strftime(FORMAT), max(_moments(taken), default=None)
    return max(now, after(newest.strftime(FORMAT))) if newest else now

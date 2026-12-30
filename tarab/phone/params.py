"""What a request says after the question mark."""

from __future__ import annotations

from urllib.parse import parse_qs

from .refusal import MISSING, Refusal

MAX_FIELDS = 100
FURTHEST = 10_000_000
"""No library has so many songs."""


class Params:
    """The parameters of a request by name; one may be there several times."""

    def __init__(self, query: str) -> None:
        """Raises `Refusal` for more than `MAX_FIELDS`."""
        try:
            self._values = parse_qs(query, keep_blank_values=True, max_num_fields=MAX_FIELDS)
        except ValueError:
            too_many = Refusal(MISSING, "There are too many parameters.")
            raise too_many from None

    def get(self, name: str, default: str = "") -> str:
        """The first one called `name`."""
        return self._values.get(name, [default])[0]

    def every(self, name: str) -> list[str]:
        """All that are called `name`."""
        return self._values.get(name, [])

    def need(self, name: str) -> str:
        """Like `get`. Raises `Refusal` when it is missing or empty; `name` is one of ours."""
        value = self.get(name)
        if not value:
            raise Refusal(MISSING, f"Required parameter is missing: {name}")
        return value

    def number(self, name: str, default: int, most: int) -> int:
        """A whole number from 0 to `most`; anything else is `default`."""
        value = self.get(name)
        if not (value.isascii() and value.isdigit()) or len(value) > len(str(most)) + 1:
            return default
        return min(int(value), most)

    def page(self, size: str, offset: str, default: int, most: int) -> tuple[int, int]:
        """How many were asked for by the name `size`, and how many come before them."""
        return self.number(size, default, most), self.number(offset, 0, FURTHEST)

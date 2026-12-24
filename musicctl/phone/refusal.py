"""Why a request is refused, in the words and numbers of the Subsonic API."""

from __future__ import annotations

FAILED = 0
MISSING = 10
WRONG_LOGIN = 40
OTHER_LOGIN = 42
NOT_ALLOWED = 50
NOT_FOUND = 70
"""Apps do not show this one as a fault, so it is also the answer to what musicctl does not have."""


class Refusal(Exception):
    """
    The answer to a request that is not carried out.

    Its text goes to the phone and into the log: it never repeats what was asked.
    """

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

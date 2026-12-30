"""
Who may ask: one user, with a password that Tarab made.

Apps send `md5(password + salt)` with a salt of their own, so the password must be there in plain text, and whoever
overhears a request can use it again. That is why it is made for this alone, and why the way to the phone has to be
encrypted.
"""

from __future__ import annotations

import hashlib
import hmac

from .params import Params
from .refusal import MISSING, OTHER_LOGIN, WRONG_LOGIN, Refusal

OTHER_WAYS = ("p", "apiKey")
"""A password in plain text, and a key of OpenSubsonic."""


def _same(one: str, other: str) -> bool:
    return hmac.compare_digest(one.encode("utf-8", "replace"), other.encode("utf-8", "replace"))


class Login:
    """The user that apps log in as."""

    def __init__(self, user: str, password: str, before: str = "") -> None:
        """
        Raises `ValueError` without a user or a password: then everybody could log in.

        Args:
            before: What the same user was called once; it still counts.
        """
        if not user or not password:
            raise ValueError("A login needs a user and a password.")
        self.user = user
        self._names = [name for name in (user, before) if name]
        self._password = password

    def check(self, params: Params) -> None:
        """
        Raises `Refusal` unless `params` prove the password.

        All comparisons are always made: the time says nothing about which one failed.
        """
        user, token, salt = params.get("u"), params.get("t"), params.get("s")
        if not token and any(params.get(name) for name in OTHER_WAYS):
            raise Refusal(OTHER_LOGIN, "Log in with a token and a salt.")
        if not (user and token and salt):
            raise Refusal(MISSING, "Required parameter is missing: u, t or s")
        expected = hashlib.md5((self._password + salt).encode("utf-8", "replace")).hexdigest()
        known = [_same(user, name) for name in self._names]
        right_token = _same(token.lower(), expected)
        if not (any(known) and right_token):
            raise Refusal(WRONG_LOGIN, "Wrong username or password.")

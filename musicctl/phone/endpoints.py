"""The table of what apps can ask for. There is nothing else, and each entry says what it does."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .answers import Data
from .params import Params

ROLES = {
    "scrobblingEnabled": True,
    "streamRole": True,
    "downloadRole": True,
    "adminRole": False,
    "settingsRole": False,
    "uploadRole": False,
    "playlistRole": False,
    "coverArtRole": False,
    "commentRole": False,
    "podcastRole": False,
    "jukeboxRole": False,
    "shareRole": False,
    "videoConversionRole": False,
}
"""What the user may do, by the names of the Subsonic API."""


@dataclass(frozen=True)
class Asked:
    """A request that may be answered."""

    params: Params
    user: str


@dataclass(frozen=True)
class Endpoint:
    """
    One name after `/rest/`.

    Attributes:
        public: It is answered without a login, as OpenSubsonic wants it.
    """

    answer: Callable[[Asked], Data]
    public: bool = False


def _nothing(_asked: Asked) -> Data:
    return {}


def _license(_asked: Asked) -> Data:
    return {"license": {"valid": True}}


def _extensions(_asked: Asked) -> Data:
    return {"openSubsonicExtensions": []}


def _user(asked: Asked) -> Data:
    """Only about the one who asks, whoever the request names."""
    return {"user": {"username": asked.user, **ROLES}}


ENDPOINTS: dict[str, Endpoint] = {
    "ping": Endpoint(_nothing),
    "getLicense": Endpoint(_license),
    "getOpenSubsonicExtensions": Endpoint(_extensions, public=True),
    "getUser": Endpoint(_user),
}

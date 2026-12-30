"""A request that may be answered, and what an answer to it is."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .answers import Data
from .attachment import Attachment
from .library import Library
from .params import Params


@dataclass(frozen=True)
class Asked:
    """What was asked, by whom, and of which library."""

    params: Params
    user: str
    library: Library


@dataclass(frozen=True)
class Endpoint:
    """
    One name after `/rest/`.

    Attributes:
        public: It is answered without a login, as OpenSubsonic wants it.
    """

    answer: Callable[[Asked], Data | Attachment]
    public: bool = False

"""From the address of a request to its answer: login first, then the table of endpoints."""

from __future__ import annotations

import logging
from collections.abc import Callable
from urllib.parse import urlsplit

from ..core.lock import LibraryBusyError
from ..errors import MusicctlError
from .answers import DEFAULT_FORMAT, Answer, Data, answer, refused
from .asked import Asked, Endpoint
from .attachment import Attachment
from .endpoints import ENDPOINTS
from .library import Library
from .limits import Tries
from .login import Login
from .params import Params
from .refusal import FAILED, NOT_FOUND, Refusal

log = logging.getLogger("musicctl")

PREFIX = "/rest/"
SUFFIX = ".view"
"""Older apps add it to every name."""


class Api:
    """Answers the requests of the phone."""

    def __init__(
        self,
        login: Login,
        library: Library,
        tries: Tries | None = None,
        seen: Callable[[str], object] = lambda app: None,
    ) -> None:
        """`seen` hears the name of the app after each login that worked."""
        self._login = login
        self._library = library
        self._tries = tries or Tries()
        self._seen = seen

    def answer(self, target: str, address: str) -> Answer | Attachment:
        """
        The answer to a request for `target` (path and query) that came from `address`.

        A fault is named in the log by its kind only: its text could hold what was asked.
        """
        form = DEFAULT_FORMAT
        try:
            path, query = _split(target)
            params = Params(query)
            form = params.get("f", DEFAULT_FORMAT)
            found = self._found(path, params, address)
            return found if isinstance(found, Attachment) else answer(form, found)
        except Refusal as exc:
            return refused(form, exc)
        except LibraryBusyError:
            return refused(form, Refusal(FAILED, "The library is being changed. Try again in a moment."))
        except (MusicctlError, OSError) as exc:
            log.warning("phone: a request failed: %s", type(exc).__name__)
            return refused(form, Refusal(FAILED, "musicctl could not answer this."))

    def _found(self, path: str, params: Params, address: str) -> Data | Attachment:
        """An endpoint that there is not is only named after the login."""
        endpoint = _endpoint(path)
        if endpoint is None or not endpoint.public:
            self._tries.check(address, lambda: self._login.check(params))
            self._seen(params.get("c"))
        if endpoint is None:
            raise Refusal(NOT_FOUND, "musicctl does not have this.")
        return endpoint.answer(Asked(params, self._login.user, self._library))


def _split(target: str) -> tuple[str, str]:
    try:
        parts = urlsplit(target)
    except ValueError:
        unreadable = Refusal(NOT_FOUND, "musicctl does not have this.")
        raise unreadable from None
    return parts.path, parts.query


def _endpoint(path: str) -> Endpoint | None:
    if not path.startswith(PREFIX):
        return None
    return ENDPOINTS.get(path.removeprefix(PREFIX).removesuffix(SUFFIX))

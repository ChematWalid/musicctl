"""The login to YouTube Music that is in request headers, as each browser copies them."""

from __future__ import annotations

import re

from ..errors import MusicctlError

ORIGIN = "https://music.youtube.com"
KEPT = ("cookie", "user-agent", "x-goog-authuser", "x-goog-pageid", "x-goog-visitor-id")
"""
The headers that say who asks. All others belong to the one request that was copied.

YouTube answers a header that it does not know, such as `/youtubei/v1/browse: https`, with a web page: that is what
the first lines of Chrome become when names and values are read in pairs.
"""
ACCOUNT_COOKIE = "__Secure-3PAPISID"
"""What each request is signed with; only a browser that is logged in has it."""
_LINE = re.compile(rf"^\s*\"?({'|'.join(KEPT)})\"?\s*(?::\s*(.*))?$", re.IGNORECASE)
"""`name: value`, the same in quotes ("copy as fetch"), or the name alone, with the value in the next line."""
_CURL_HEADER = re.compile(r"""\s(?:-H|--header)\s+\$?(\^?["'])(.*?)\1(?=\s|$)""", re.DOTALL)
_CURL_COOKIE = re.compile(r"""\s(?:-b|--cookie)\s+\$?(\^?["'])(.*?)\1(?=\s|$)""", re.DOTALL)
AGAIN = "Copy the request headers of a request named “browse” while you are logged in to YouTube Music."


def login_headers(copied: str) -> dict[str, str]:
    """
    What ytmusicapi needs of `copied`: the request headers of Chrome, Edge or Firefox, or "copy as cURL" or "fetch".

    The cookie that signs comes first, for Python stops to read at an odd one, and only once: with it twice, YouTube
    answers as if nobody was logged in.

    Some requests do not name the slot of the account. Then it is 0, the first one: right unless there are several.

    Raises:
        MusicctlError: When there is no login in it.
    """
    found = _of_curl(copied) if copied.lstrip().startswith("curl ") else _of_lines(copied)
    cookie = found.get("cookie", "")
    if not cookie:
        raise MusicctlError(f"There is no cookie in what you copied. {AGAIN}", action="login_ytmusic")
    cookies = [part for part in re.split(r";\s*", cookie) if part]
    account = [part for part in cookies if re.match(f"{ACCOUNT_COOKIE}=.", part)]
    if not account:
        raise MusicctlError(
            f"What you copied is from a browser without a login. {AGAIN}", action="login_ytmusic"
        )
    return (
        {"user-agent": "Mozilla/5.0", "x-goog-authuser": "0"}
        | found
        | {
            "accept": "*/*",
            "authorization": "SAPISIDHASH",
            "cookie": "; ".join([account[0], *(part for part in cookies if part not in account)]),
            "origin": ORIGIN,
        }
    )


def _of_lines(copied: str) -> dict[str, str]:
    """The first of each name counts: the headers of an answer can come after those of the request."""
    lines = [line for line in copied.splitlines() if line.strip()]
    found: dict[str, str] = {}
    for line, following in zip(lines, [*lines[1:], ""], strict=False):
        if match := _LINE.match(line):
            found.setdefault(match[1].lower(), _plain(match[2] or following))
    return found


def _plain(value: str) -> str:
    """Without the quotes and the comma of "copy as fetch"."""
    value = value.strip()
    quoted = re.fullmatch(r'"(.*)",?', value)
    return quoted[1].replace('\\"', '"') if quoted else value


def _of_curl(copied: str) -> dict[str, str]:
    """For `cmd`, a `^` is before each quote and special character."""
    text = re.sub(r"\^(.)", r"\1", copied) if '^"' in copied else copied
    headers = _of_lines("\n".join(match[2] for match in _CURL_HEADER.finditer(text)))
    cookie = _CURL_COOKIE.search(text)
    return headers | ({"cookie": cookie[2]} if cookie else {})

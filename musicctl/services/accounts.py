"""The logins musicctl uses: whether each one works, and removing it. No secret ever leaves this module."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from ..actions import Action, login
from ..core.config import MusicConfig
from ..core.secrets import SECRETS, get_secret
from ..download.spotdl_env import spotdl_python
from ..errors import MusicctlError, UnreadableError
from ..history import lastfm
from ..platform.files import remove
from ..platform.reading import read_text
from ..sources.spotify import auth as spotify
from . import ytmusic

State = Literal["connected", "expired", "disconnected", "unconfigured"]


class LoginRefused(MusicctlError):
    """The service answered that the saved login is no longer valid."""


@dataclass(frozen=True)
class AccountStatus:
    """What is known about one login.

    Attributes:
        account: User name, when known.
        detail: Why it does not work, or what could not be checked.
        action: What helps.
        confirmed: The service has just said that it accepts the login.
    """

    service: str
    state: State
    account: str | None = None
    detail: str | None = None
    action: Action = ""
    confirmed: bool = False


@dataclass(frozen=True)
class Account:
    """One service musicctl can log in to.

    Attributes:
        file: Where the login is saved; `auth SERVICE --logout` deletes it.
        missing: What must be set up before a login is possible ("" when nothing is missing).
        read: State of the saved login for the JSON object in `file`, without network.
        ask: Account name according to the service. Raises `LoginRefused`, or another
            `MusicctlError` when the service cannot be asked.
        before: What helps when something is missing.
    """

    file: Callable[[MusicConfig], Path]
    missing: Callable[[], str]
    read: Callable[[dict[str, Any]], tuple[State, str | None, str | None]]
    ask: Callable[[MusicConfig], str | None]
    before: Action = ""


def account_status(cfg: MusicConfig, service: str, check: bool = False) -> AccountStatus:
    """State of the login for `service`; `check` asks the service whether it still accepts it."""
    found = _status(cfg, service, check)
    helps: dict[State, Action] = {"connected": "", "unconfigured": ACCOUNTS[service].before}
    return replace(found, action=helps.get(found.state, login(service)))


def _status(cfg: MusicConfig, service: str, check: bool) -> AccountStatus:
    account = ACCOUNTS[service]
    if missing := account.missing():
        return AccountStatus(service, "unconfigured", detail=missing)
    try:
        saved = json.loads(read_text(account.file(cfg)))
    except FileNotFoundError:
        return AccountStatus(service, "disconnected")
    except (UnreadableError, ValueError) as exc:
        reason = exc.reason if isinstance(exc, UnreadableError) else "it is damaged"
        return AccountStatus(service, "expired", detail=f"The saved login cannot be read: {reason}.")
    if not isinstance(saved, dict) or not saved:
        return AccountStatus(service, "expired", detail="The saved login is damaged.")
    found = AccountStatus(service, *account.read(saved))
    if not check or found.state != "connected":
        return found
    try:
        return replace(found, account=account.ask(cfg) or found.account, confirmed=True)
    except LoginRefused as exc:
        return replace(found, state="expired", detail=str(exc))
    except MusicctlError as exc:
        return replace(found, detail=str(exc))


def log_out(cfg: MusicConfig, service: str) -> AccountStatus:
    """Delete the saved login of `service`; returns the state after it. The service itself is not told."""
    path = ACCOUNTS[service].file(cfg)
    try:
        remove(path, missing_ok=True)
    except OSError as exc:
        raise MusicctlError(f"Cannot delete the login {path}: {exc.strerror}") from exc
    return account_status(cfg, service)


def _needs_spotdl() -> str:
    try:
        spotdl_python()
    except MusicctlError as exc:
        return str(exc)
    return ""


def _needs_lastfm_keys() -> str:
    missing = [n for n in ("lastfm.api_key", "lastfm.api_secret") if get_secret(n) is None]
    if not missing:
        return ""
    return (
        f"Not set: {' and '.join(SECRETS[name].label for name in missing)}. "
        f"You get them at {SECRETS[missing[0]].page}"
    )


def _read_spotify(saved: dict[str, Any]) -> tuple[State, str | None, str | None]:
    """The access token of Spotify is renewed when it is used."""
    if saved.get("refresh_token"):
        return "connected", None, None
    return "expired", None, "The saved login cannot be renewed."


def _read_ytmusic(saved: dict[str, Any]) -> tuple[State, str | None, str | None]:
    """The cookies of a browser do not tell when they end."""
    return "connected", None, None


def _read_lastfm(saved: dict[str, Any]) -> tuple[State, str | None, str | None]:
    if saved.get("key"):
        return "connected", str(saved["name"]) if saved.get("name") else None, None
    return "disconnected", None, "A login was started but not finished."


def _ask(helper: Callable[[MusicConfig], dict[str, Any]]) -> Callable[[MusicConfig], str | None]:
    """`Account.ask` for a helper that answers `{"account"}` or `{"refused": reason}`."""

    def ask(cfg: MusicConfig) -> str | None:
        answer = helper(cfg)
        if refused := answer.get("refused"):
            raise LoginRefused(str(refused))
        return str(answer["account"]) if answer.get("account") else None

    return ask


def _ask_lastfm(cfg: MusicConfig) -> str | None:
    try:
        return lastfm.session_user(cfg)
    except lastfm.LastFMError as exc:
        if exc.code in lastfm.REFUSED:
            raise LoginRefused(str(exc)) from exc
        raise


ACCOUNTS: dict[str, Account] = {
    "spotify": Account(
        lambda cfg: spotify.token_file(),
        _needs_spotdl,
        _read_spotify,
        _ask(spotify.check_auth),
        "install_programs",
    ),
    "ytmusic": Account(
        ytmusic.auth_file, _needs_spotdl, _read_ytmusic, _ask(ytmusic.check_auth), "install_programs"
    ),
    "lastfm": Account(lastfm.session_path, _needs_lastfm_keys, _read_lastfm, _ask_lastfm, "set_secret"),
}

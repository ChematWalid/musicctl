"""The server for the phone, seen from this computer: its settings, its password, and how it is doing."""

from __future__ import annotations

import ipaddress
import json
import secrets as chance
import socket
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.secrets import saved_secret
from ..errors import NoTimersError, SettingError
from ..platform import former
from ..platform.reading import read_json_if_there
from ..settings.secrets import save
from . import timers

PASSWORD = "phone.password"
"""Its name in secrets.toml. It is none of `SECRETS`: nobody types it here."""
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"
"""None that looks like another one: it is typed on a phone."""
GROUPS, GROUP = 5, 5
"""25 letters of 31: 123 bits."""
SEEN = "phone-seen.json"
THIS_COMPUTER, EVERYWHERE = "127.0.0.1", "0.0.0.0"
HOSTS = {"tailscale": THIS_COMPUTER, "home": EVERYWHERE}
"""Where the server listens, by `[phone] reach`."""
PORTS = range(1024, 65536)
"""Those that need no special rights."""
SOMEWHERE = ("192.0.2.1", 9)
"""An address that nobody has (RFC 5737)."""


@dataclass(frozen=True)
class PhoneSettings:
    """`[phone]` of the config."""

    reach: str = "tailscale"
    port: int = 8766
    user: str = "tarab"

    @property
    def host(self) -> str:
        return HOSTS[self.reach]


DEFAULTS = PhoneSettings()
BEFORE = {DEFAULTS.user: former.NAME}
"""The user that an app may still log in as, which was set up when Tarab was called musicctl."""


@dataclass(frozen=True)
class App:
    """
    A music app whose requests Tarab knows.

    Attributes:
        tried: With the app itself on a `phone` or in an `emulator`, or only its `requests`, taken from its source.
        hint: What to set there.
    """

    name: str
    system: str
    page: str
    tried: Literal["requests", "emulator", "phone"] = "requests"
    hint: str = ""


APPS = (
    App("Tempus", "Android", "https://github.com/eddyizm/tempus", "phone"),
    App(
        "Amperfy",
        "iPhone",
        "https://github.com/BLeeEZ/amperfy",
        hint="Songs that are no MP3: set the format for streaming to Raw or Original in its settings.",
    ),
    App("Subtracks", "Android", "https://github.com/austinried/subtracks"),
)


def settings(cfg: MusicConfig) -> PhoneSettings:
    """What the config says. Raises `SettingError` for what cannot be."""
    table = cfg.section("phone")
    known = {name: table[name] for name in asdict(DEFAULTS) if name in table}
    found = PhoneSettings(**known)
    if found.reach not in HOSTS:
        raise SettingError("phone.reach", f"must be one of {', '.join(HOSTS)}.")
    if type(found.port) is not int or found.port not in PORTS:
        raise SettingError("phone.port", f"must be a number from {PORTS[0]} to {PORTS[-1]}.")
    if not isinstance(found.user, str) or not found.user.strip():
        raise SettingError("phone.user", "must be a name.")
    return found


def new_password(cfg: MusicConfig) -> dict[str, str]:
    """Make a password, which takes the place of the old one, and return it with the user. It is shown only here."""
    user = settings(cfg).user
    password = "-".join("".join(chance.choice(LETTERS) for _ in range(GROUP)) for _ in range(GROUPS))
    save(cfg, PASSWORD, password)
    return {"user": user, "password": password}


def password(cfg: MusicConfig) -> str:
    """The present one; the first time it is made."""
    return saved_secret(PASSWORD) or new_password(cfg)["password"]


def note_seen(cfg: MusicConfig, app: str) -> None:
    """Remember that an app has just logged in."""
    seen = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "app": app}
    atomic_write_text(cfg.state_dir / SEEN, json.dumps(seen))


def _last_seen(cfg: MusicConfig) -> dict[str, str] | None:
    try:
        seen = read_json_if_there(cfg.state_dir / SEEN, None)
        return {"at": str(seen["at"]), "app": str(seen["app"])} if seen else None
    except (ValueError, KeyError, TypeError):
        return None


def _near(found: list[str]) -> list[str]:
    ways = (ipaddress.ip_address(address) for address in dict.fromkeys(found))
    return [str(way) for way in ways if way.is_private and not way.is_loopback]


def _at_home() -> list[str]:
    """
    The address of this computer in the network at home: the one it uses for the way out.

    Without a way out, all that it has. Else those are left out: Docker alone can add a dozen that no phone reaches.
    """
    with suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way_out:
        way_out.connect(SOMEWHERE)
        if near := _near([way_out.getsockname()[0]]):
            return near
    with suppress(OSError):
        return _near(
            [str(row[4][0]) for row in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
        )
    return []


def addresses(chosen: PhoneSettings) -> list[str]:
    """Where the server answers: on this computer, or in the network at home."""
    hosts = _at_home() if chosen.reach == "home" else [THIS_COMPUTER]
    return [f"http://{host}:{chosen.port}" for host in hosts]


def status(cfg: MusicConfig) -> dict[str, Any]:
    """How it is doing, as JSON; docs/GUIDE.md describes it. `why` says why the system cannot run it."""
    chosen, why = settings(cfg), ""
    try:
        now = timers.status(cfg, "phone")
    except NoTimersError as exc:
        why = str(exc.__cause__ or exc)
        now = timers.TimerStatus("phone", enabled=False, possible=False, running=timers.runs(cfg, "phone"))
    return {
        "on": now.enabled,
        "running": now.running,
        "possible": now.possible,
        "why": why,
        "ok": now.ok if now.enabled else None,
        "reach": chosen.reach,
        "addresses": addresses(chosen),
        "user": chosen.user,
        "has_password": saved_secret(PASSWORD) is not None,
        "last_seen": _last_seen(cfg),
        "apps": [asdict(app) for app in APPS],
    }


def turn_on(cfg: MusicConfig) -> None:
    """Have the system run it. Raises `TarabError` when it does not; a password is there then all the same."""
    settings(cfg)
    password(cfg)
    timers.enable(cfg, "phone")


def turn_off(cfg: MusicConfig) -> None:
    """Raises `TarabError` if the system refuses."""
    timers.disable(cfg, "phone")

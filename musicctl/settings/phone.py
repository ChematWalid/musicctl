"""The settings of the server for the phone."""

from __future__ import annotations

from ..services import phone
from . import choices
from .base import Setting

PHONE = [
    Setting(
        "phone.reach",
        "choice",
        "How the phone gets here",
        phone.DEFAULTS.reach,
        "With Tailscale, only this computer itself is asked, and Tailscale brings it to your phone.",
        choices=choices.phone_reach,
    ),
    Setting(
        "phone.port",
        "number",
        "Port",
        phone.DEFAULTS.port,
        "A part of the address. Only needed when another program has the same one.",
        advanced=True,
        min=phone.PORTS[0],
        max=phone.PORTS[-1],
    ),
    Setting("phone.user", "text", "User name for the app", phone.DEFAULTS.user, advanced=True),
]

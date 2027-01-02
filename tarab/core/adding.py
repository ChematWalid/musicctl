"""Where songs go that are added to a playlist."""

from __future__ import annotations

from ..errors import SettingError
from .config import MusicConfig

TOP, BOTTOM = "top", "bottom"
SETTING = ("library", "add_to")
ENDS = {TOP: "start", BOTTOM: "end"}
"""The values of the setting, and the position that each one means."""


def position_for_new(cfg: MusicConfig, asked: str | None = None) -> str:
    """
    The position for songs that are added: `asked` if the user named one, else as `[library] add_to` says.

    Raises:
        SettingError: If the setting has another value than those of `ENDS`.
    """
    if asked is not None:
        return asked
    section, key = SETTING
    chosen = cfg.section(section).get(key, TOP)
    if not isinstance(chosen, str) or chosen not in ENDS:
        raise SettingError(".".join(SETTING), f"must be one of {', '.join(ENDS)}.")
    return ENDS[chosen]

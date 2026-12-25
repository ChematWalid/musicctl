"""`[update] mode`: who looks for new versions, and the timer that belongs to it."""

from __future__ import annotations

import logging

from ..core.config import MusicConfig, resolve_config_path
from ..errors import MusicctlError, SettingError
from ..services import timers

log = logging.getLogger("musicctl")

ASK, AUTO, OFF = "ask", "auto", "off"
MODES = {ASK: "Check and ask me", AUTO: "Update by itself", OFF: "Only when I look"}
SETTING = "update.mode"
TIMER = "update"


def mode(cfg: MusicConfig) -> str:
    """The present one. Raises `SettingError` for a value that is none."""
    found = cfg.section("update").get("mode", ASK)
    if not isinstance(found, str) or found not in MODES:
        raise SettingError(SETTING, f"must be one of {', '.join(MODES)}.")
    return found


def _is_the_default(cfg: MusicConfig) -> bool:
    """Whether musicctl would find this config without being told: there is one timer, and one installation."""
    return cfg.path is None or cfg.path.resolve() == resolve_config_path().resolve()


def follow(cfg: MusicConfig, wanted: str) -> None:
    """
    Let the system update musicctl once a day in the mode `AUTO`, and not in another one.

    Raises:
        MusicctlError: If it is `AUTO` and the system does not do it, or `cfg` is another config than the default.
    """
    if not _is_the_default(cfg):
        if wanted == AUTO:
            raise MusicctlError(f"Only {resolve_config_path()} can say that musicctl updates by itself.")
        return
    try:
        if timers.status(cfg, TIMER).enabled != (wanted == AUTO):
            (timers.enable if wanted == AUTO else timers.disable)(cfg, TIMER)
    except MusicctlError as exc:
        if wanted == AUTO:
            raise
        log.debug("The timer for updates is left as it is: %s", exc)


def keep_together(cfg: MusicConfig) -> None:
    """`follow` for a setting that somebody may have changed by hand. A system that refuses is a warning."""
    wanted = mode(cfg)
    try:
        if _is_the_default(cfg):
            follow(cfg, wanted)
    except MusicctlError as exc:
        log.warning("musicctl cannot update by itself: %s", exc)

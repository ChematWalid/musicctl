"""
Units of the user's systemd that run musicctl: written, turned on and off, and asked how they went.

A unit that the user wrote or copied themselves is turned on and off, but never changed or deleted.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..core.config import DEFAULT_CONFIG_PATH, MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.lock import lock_holder
from ..errors import MusicctlError, UsageError
from .watch import LOCK_FILENAME as WATCH_LOCK

MARK = "# Written by `musicctl timer`, which also removes it."
SYSTEMCTL_SECONDS = 30
OUR_PATH = "%h/.local/bin:/usr/local/bin:/usr/bin:/bin"


@dataclass(frozen=True)
class Timer:
    """One thing that systemd runs, once a day or all the time.

    Attributes:
        unit: Name of its units, without `.timer`.
        command: What it runs, after `musicctl`.
        delay: How much later than planned it may start, so that not all timers start at once.
        lock: Of a command that runs all the time: the file it locks, so that it runs only once.
    """

    unit: str
    description: str
    command: tuple[str, ...]
    delay: str = "20m"
    lock: str = ""


TIMERS = {
    "daily": Timer(
        "musicctl-daily-recommend",
        "Daily music recommendation playlist",
        ("--lock-timeout", "3600", "recommend", "--daily", "--if-due"),
    ),
    "watch": Timer("musicctl-watch", "Count what players play", ("watch", "--wait"), lock=WATCH_LOCK),
}


@dataclass(frozen=True)
class TimerStatus:
    """How a timer is doing; unknown values are None.

    Attributes:
        own: The user wrote its units: musicctl does not change them.
        at: The time of day it is set to, when musicctl wrote it.
        next: When it runs next, ISO 8601.
        last: When it ran last.
        ok: Whether that worked; of one that runs all the time, whether systemd has it running.
        running: Of one that runs all the time: it does its work now, whoever started it.
        elsewhere: It was not systemd that started what is `running`.
    """

    name: str
    enabled: bool
    own: bool = False
    at: str | None = None
    next: str | None = None
    last: str | None = None
    ok: bool | None = None
    running: bool = False
    elsewhere: bool = False


def _folder() -> Path:
    return Path("~/.config/systemd/user").expanduser()


def _files(timer: Timer) -> tuple[Path, ...]:
    """Its service and, unless it runs all the time, its timer unit. The last one is turned on and off."""
    names = ("service",) if timer.lock else ("service", "timer")
    return tuple(_folder() / f"{timer.unit}.{name}" for name in names)


def _is_own(timer: Timer) -> bool:
    return any(path.exists() and MARK not in path.read_text(encoding="utf-8") for path in _files(timer))


def _systemctl(*args: str) -> str:
    """What `systemctl --user` prints. Raises `MusicctlError` when it fails."""
    if shutil.which("systemctl") is None:
        raise MusicctlError("Timers need systemd, which is not on this computer.")
    try:
        done = subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=SYSTEMCTL_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MusicctlError(f"systemd does not answer: {exc}") from exc
    if done.returncode != 0:
        raise MusicctlError(f"systemd refused: {done.stderr.strip() or done.returncode}")
    return done.stdout


def _word(text: str) -> str:
    """`text` as one word of `ExecStart`."""
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{text}"'


def _command(cfg: MusicConfig, timer: Timer) -> str:
    program = shutil.which("musicctl")
    words = [program] if program else [sys.executable, "-m", "musicctl"]
    if cfg.path is not None and cfg.path != DEFAULT_CONFIG_PATH:
        words += ["-c", str(cfg.path)]
    return " ".join([*map(_word, words), *timer.command])


def _units(cfg: MusicConfig, timer: Timer, at: str | None) -> tuple[str, ...]:
    """The text of each of `_files`."""
    if timer.lock:
        return (_steady_service(cfg, timer),)
    service = f"""{MARK}
[Unit]
Description={timer.description}
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart={_command(cfg, timer)}
Environment="PATH={OUR_PATH}"
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=6
"""
    when = f"OnCalendar=*-*-* {at}:00" if at else f"OnCalendar=daily\nRandomizedDelaySec={timer.delay}"
    schedule = f"""{MARK}
[Unit]
Description={timer.description} (timer)

[Timer]
{when}
Persistent=true

[Install]
WantedBy=timers.target
"""
    return service, schedule


def _steady_service(cfg: MusicConfig, timer: Timer) -> str:
    return f"""{MARK}
[Unit]
Description={timer.description}

[Service]
ExecStart={_command(cfg, timer)}
Environment="PATH={OUR_PATH}"
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
"""


def enable(cfg: MusicConfig, name: str, at: str | None = None) -> TimerStatus:
    """
    Turn a timer on.

    Args:
        at: Time of day, `HH:MM` (default: the present one, else soon after midnight). None for one that
            runs all the time.

    Raises:
        UsageError: For a bad time, or for one when the units are the user's own.
        MusicctlError: If systemd does not do it.
    """
    timer = TIMERS[name]
    if at is not None and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        raise UsageError(f"--at is a time like 07:30, not {at!r}.")
    if at is not None and timer.lock:
        raise UsageError(f"{name} runs all the time, so it takes no --at.")
    if _is_own(timer):
        if at is not None:
            raise UsageError(f"You wrote {_files(timer)[1]} yourself: set the time there.")
    else:
        _folder().mkdir(parents=True, exist_ok=True)
        for path, text in zip(_files(timer), _units(cfg, timer, at or _time(timer)), strict=True):
            atomic_write_text(path, text)
        _systemctl("daemon-reload")
    unit = _files(timer)[-1].name
    _systemctl("enable", "--now", unit)
    if at is not None:
        _systemctl("restart", unit)
    return status(cfg, name)


def disable(cfg: MusicConfig, name: str) -> TimerStatus:
    """Turn a timer off, and remove its units if musicctl wrote them. Raises `MusicctlError` if systemd refuses."""
    timer = TIMERS[name]
    main = _files(timer)[-1]
    if not main.exists():
        return status(cfg, name)
    _systemctl("disable", "--now", main.name)
    if not _is_own(timer):
        for path in _files(timer):
            path.unlink(missing_ok=True)
        _systemctl("daemon-reload")
    return status(cfg, name)


def _time(timer: Timer) -> str | None:
    """The time of day in a timer unit that musicctl wrote."""
    path = _files(timer)[-1]
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    found = re.search(r"^OnCalendar=\*-\*-\* (\d\d:\d\d):00$", text, re.M)
    return found[1] if found else None


def status(cfg: MusicConfig, name: str) -> TimerStatus:
    """How the timer is doing. Raises `MusicctlError` without systemd."""
    timer = TIMERS[name]
    if timer.lock:
        return _steady_status(cfg, name, timer)
    wanted = ("UnitFileState", "ActiveState", "NextElapseUSecRealtime", "LastTriggerUSec")
    found = _show(f"{timer.unit}.timer", wanted)
    last = _moment(found.get("LastTriggerUSec", ""))
    result = _show(f"{timer.unit}.service", ("Result", "ActiveState"))
    return TimerStatus(
        name,
        found.get("UnitFileState") == "enabled" or found.get("ActiveState") == "active",
        _is_own(timer),
        _time(timer),
        _moment(found.get("NextElapseUSecRealtime", "")),
        last,
        result.get("Result") == "success" if last and result.get("ActiveState") != "activating" else None,
    )


def _steady_status(cfg: MusicConfig, name: str, timer: Timer) -> TimerStatus:
    found = _show(f"{timer.unit}.service", ("UnitFileState", "ActiveState", "MainPID", "Result"))
    holder = lock_holder(cfg.state_dir, timer.lock)
    enabled = found.get("UnitFileState") == "enabled" or found.get("ActiveState") == "active"
    return TimerStatus(
        name,
        enabled,
        _is_own(timer),
        ok=(found.get("Result"), found.get("ActiveState")) == ("success", "active") if enabled else None,
        running=holder is not None,
        elsewhere=holder is not None and str(holder) != found.get("MainPID"),
    )


def _show(unit: str, names: tuple[str, ...]) -> dict[str, str]:
    lines = _systemctl("show", unit, "--timestamp=unix", f"--property={','.join(names)}").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def _moment(text: str) -> str | None:
    """`@1700000000` as ISO 8601; nothing else is a time."""
    if not re.fullmatch(r"@\d+", text) or text == "@0":
        return None
    return datetime.fromtimestamp(int(text[1:])).astimezone().isoformat()

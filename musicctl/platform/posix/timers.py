"""
Units of the user's systemd: written, turned on and off, and asked how they went.

A unit that the user wrote or copied themselves is turned on and off, but never changed or deleted.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from ...errors import MusicctlError, UsageError
from ..task import Task, TaskState
from ..writing import atomic_write_text

MARK = "# Written by `musicctl timer`, which also removes it."
SYSTEMCTL_SECONDS = 30
OUR_PATH = "%h/.local/bin:/usr/local/bin:/usr/bin:/bin"
OLD_TIMER = "spotify-sync.timer"


def _folder() -> Path:
    return Path("~/.config/systemd/user").expanduser()


def _files(task: Task) -> tuple[Path, ...]:
    """Its service and, unless it runs all the time, its timer unit. The last one is turned on and off."""
    names = ("service",) if task.steady else ("service", "timer")
    return tuple(_folder() / f"{task.name}.{name}" for name in names)


def _is_own(task: Task) -> bool:
    return any(path.exists() and MARK not in path.read_text(encoding="utf-8") for path in _files(task))


def _systemctl(*args: str) -> str:
    """What `systemctl --user` prints. Raises `MusicctlError` when it fails."""
    if shutil.which("systemctl") is None:
        raise MusicctlError("Timers need systemd, which is not on this computer.")
    try:
        done = subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=SYSTEMCTL_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MusicctlError(f"systemd does not answer: {exc}") from exc
    if done.returncode != 0:
        raise MusicctlError(f"systemd refused: {done.stderr.strip() or done.returncode}")
    return done.stdout


def quoted(text: str) -> str:
    """`text` as one word of `ExecStart`."""
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{text}"'


def _command(task: Task) -> str:
    return " ".join([*map(quoted, task.program), *task.arguments])


def _units(task: Task, at: str | None) -> tuple[str, ...]:
    """The text of each of `_files`."""
    if task.steady:
        return (_steady_service(task),)
    service = f"""{MARK}
[Unit]
Description={task.description}
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart={_command(task)}
Environment="PATH={OUR_PATH}"
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=6
"""
    when = f"OnCalendar=*-*-* {at}:00" if at else f"OnCalendar=daily\nRandomizedDelaySec={task.delay}"
    schedule = f"""{MARK}
[Unit]
Description={task.description} (timer)

[Timer]
{when}
Persistent=true

[Install]
WantedBy=timers.target
"""
    return service, schedule


def _steady_service(task: Task) -> str:
    return f"""{MARK}
[Unit]
Description={task.description}

[Service]
ExecStart={_command(task)}
Environment="PATH={OUR_PATH}"
Restart=on-failure
RestartSec=30

[Install]
WantedBy=default.target
"""


def enable(task: Task, at: str | None) -> None:
    """
    Turn a task on.

    Args:
        at: Time of day, `HH:MM` (default: the present one, else soon after midnight).

    Raises:
        UsageError: For a time when the units are the user's own.
        MusicctlError: If systemd does not do it.
    """
    if _is_own(task):
        if at is not None:
            raise UsageError(f"You wrote {_files(task)[-1]} yourself: set the time there.")
    else:
        _folder().mkdir(parents=True, exist_ok=True)
        for path, text in zip(_files(task), _units(task, at or _time(task)), strict=True):
            atomic_write_text(path, text)
        _systemctl("daemon-reload")
    unit = _files(task)[-1].name
    _systemctl("enable", "--now", unit)
    if at is not None:
        _systemctl("restart", unit)


def disable(task: Task) -> None:
    """Turn a task off, and remove its units if musicctl wrote them. Raises `MusicctlError` if systemd refuses."""
    main = _files(task)[-1]
    if not main.exists():
        return
    _systemctl("disable", "--now", main.name)
    if not _is_own(task):
        for path in _files(task):
            path.unlink(missing_ok=True)
        _systemctl("daemon-reload")


def _time(task: Task) -> str | None:
    """The time of day in a timer unit that musicctl wrote."""
    path = _files(task)[-1]
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    found = re.search(r"^OnCalendar=\*-\*-\* (\d\d:\d\d):00$", text, re.M)
    return found[1] if found else None


def state(task: Task) -> TaskState:
    """How the task is doing. Raises `MusicctlError` without systemd."""
    if task.steady:
        return _steady_state(task)
    wanted = ("UnitFileState", "ActiveState", "NextElapseUSecRealtime", "LastTriggerUSec")
    found = _show(f"{task.name}.timer", wanted)
    last = _moment(found.get("LastTriggerUSec", ""))
    result = _show(f"{task.name}.service", ("Result", "ActiveState"))
    return TaskState(
        found.get("UnitFileState") == "enabled" or found.get("ActiveState") == "active",
        _is_own(task),
        _time(task),
        _moment(found.get("NextElapseUSecRealtime", "")),
        last,
        result.get("Result") == "success" if last and result.get("ActiveState") != "activating" else None,
    )


def _steady_state(task: Task) -> TaskState:
    found = _show(f"{task.name}.service", ("UnitFileState", "ActiveState", "MainPID", "Result"))
    enabled = found.get("UnitFileState") == "enabled" or found.get("ActiveState") == "active"
    return TaskState(
        enabled,
        _is_own(task),
        ok=(found.get("Result"), found.get("ActiveState")) == ("success", "active") if enabled else None,
        pid=int(found.get("MainPID") or 0) or None,
    )


def _show(unit: str, names: tuple[str, ...]) -> dict[str, str]:
    lines = _systemctl("show", unit, "--timestamp=unix", f"--property={','.join(names)}").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def _moment(text: str) -> str | None:
    """`@1700000000` as ISO 8601; nothing else is a time."""
    if not re.fullmatch(r"@\d+", text) or text == "@0":
        return None
    return datetime.fromtimestamp(int(text[1:])).astimezone().isoformat()


def started_by_timer() -> bool:
    """Whether systemd started this command."""
    # It names the process it has started itself; everything started from that inherits the variable.
    started = os.environ.get("SYSTEMD_EXEC_PID") in (str(os.getpid()), str(os.getppid()))
    return started and not (sys.stdin and sys.stdin.isatty())


def where_to_look(task: Task) -> str:
    """What tells why a steady task does not run."""
    return f"`journalctl --user -u {task.name}` says why"


def print_old_timer() -> None:
    """How the timer of the former `spotify-sync` is doing."""
    print("\nSystemd timer status:", flush=True)
    subprocess.run(["systemctl", "--user", "status", OLD_TIMER, "--no-pager"], check=False)

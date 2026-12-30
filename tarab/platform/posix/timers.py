"""
Units of the user's systemd: written, turned on and off, and asked how they went.

A unit that the user wrote or copied themselves is never changed or deleted. What the settings say wins all the
same: it stands in a file of ours beside it (`NAME.timer.d/tarab.conf`), which systemd reads after it.

Units that musicctl wrote, and what it added to those of the user, keep their names until the task is turned off.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from contextlib import suppress
from datetime import datetime
from pathlib import Path

from ...errors import NoTimersError, TarabError
from .. import former
from ..programs import find_program
from ..task import Task, TaskState
from ..writing import atomic_write_text

log = logging.getLogger("tarab")

NO_SYSTEMD = "This needs systemd, which does not run here."
IS_IT_THERE = ("show", "--property=Version")
"""What the systemd of the user answers whenever it runs, whatever it thinks of our units."""
MARK = "# Written by `tarab timer`, which also removes it."
MARKS = (MARK, f"# Written by `{former.NAME} timer`, which also removes it.")
KINDS = ("service", "timer")
SYSTEMCTL_SECONDS = 30
OUR_PATH = "%h/.local/bin:/usr/local/bin:/usr/bin:/bin"
OLD_TIMER = "spotify-sync.timer"
TIME = re.compile(r"^OnCalendar=(?:\*-\*-\* )?(\d\d:\d\d)(?::00)?$", re.MULTILINE)


def _folder() -> Path:
    return Path("~/.config/systemd/user").expanduser()


def _name(task: Task) -> str:
    """What its units are called: as musicctl did while such a one is there, so that there are never two."""
    before = former.unit(task.name)
    return before if any((_folder() / f"{before}.{kind}").exists() for kind in KINDS) else task.name


def _files(task: Task) -> tuple[Path, ...]:
    """Its service and, unless it runs all the time, its timer unit. The last one is turned on and off."""
    names = KINDS[:1] if task.steady else KINDS
    return tuple(_folder() / f"{_name(task)}.{name}" for name in names)


def _is_own(task: Task) -> bool:
    texts = [path.read_text(encoding="utf-8") for path in _files(task) if path.exists()]
    return any(not any(mark in text for mark in MARKS) for text in texts)


def _addition(path: Path) -> Path:
    """The file of ours that adds to the unit `path` of the user."""
    name = former.NAME if path.name.startswith(f"{former.NAME}-") else "tarab"
    return path.with_name(f"{path.name}.d") / f"{name}.conf"


def _systemctl(*args: str) -> str:
    """What `systemctl --user` prints. Raises `NoTimersError` where no systemd runs, `TarabError` when it refuses."""
    done = _asked(*args)
    if done.returncode == 0:
        return done.stdout
    said = done.stderr.strip() or str(done.returncode)
    if _asked(*IS_IT_THERE).returncode != 0:
        log.debug("systemctl --user %s: %s", " ".join(args), said)
        raise NoTimersError(NO_SYSTEMD)
    raise TarabError(f"systemd refused: {said}")


def _asked(*args: str) -> subprocess.CompletedProcess[str]:
    if find_program("systemctl") is None:
        raise NoTimersError(NO_SYSTEMD)
    try:
        return subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=SYSTEMCTL_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TarabError(f"systemd does not answer: {exc}") from exc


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
KillMode=mixed
ExecStart={_command(task)}
Environment="PATH={OUR_PATH}"
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=6
"""
    schedule = f"""{MARK}
[Unit]
Description={task.description} (timer)

[Timer]
{_when(task, at)}
Persistent=true

[Install]
WantedBy=timers.target
"""
    return service, schedule


def _when(task: Task, at: str | None) -> str:
    return f"OnCalendar=*-*-* {at}:00" if at else f"OnCalendar=daily\nRandomizedDelaySec={task.delay}"


def _add_to_own(task: Task, at: str | None) -> None:
    """Let the units of the user do what the settings say. An empty line takes back what stands in theirs."""
    service, *timer = _files(task)
    texts = {service: f"[Service]\nExecStart=\nExecStart={_command(task)}\n"}
    if at is not None and timer:
        texts[timer[0]] = f"[Timer]\nOnCalendar=\nRandomizedDelaySec=0\n{_when(task, at)}\n"
    for path, text in texts.items():
        if path.exists():
            _addition(path).parent.mkdir(exist_ok=True)
            atomic_write_text(_addition(path), f"{MARK}\n{text}")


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
        NoTimersError: Where no systemd runs. Then nothing is written.
        TarabError: If systemd does not do it.
    """
    _systemctl(*IS_IT_THERE)
    if _is_own(task):
        _add_to_own(task, at)
    else:
        _folder().mkdir(parents=True, exist_ok=True)
        for path, text in zip(_files(task), _units(task, at or _time(task)), strict=True):
            atomic_write_text(path, text)
    _systemctl("daemon-reload")
    unit = _files(task)[-1].name
    _systemctl("enable", "--now", unit)
    if at is not None:
        _systemctl("restart", unit)


def restart(task: Task) -> None:
    """End a steady task and start it again. Raises `TarabError` if systemd does not do it."""
    _systemctl("restart", _files(task)[-1].name)


def disable(task: Task) -> None:
    """
    Turn a task off, and remove its units if Tarab wrote them. Raises `TarabError` if systemd refuses.

    The folder stays when the user has other files there.
    """
    main = _files(task)[-1]
    if not main.exists():
        return
    _systemctl("disable", "--now", main.name)
    own = _is_own(task)
    for path in _files(task):
        if not own:
            path.unlink(missing_ok=True)
        elif (added := _addition(path)).exists():
            added.unlink()
            with suppress(OSError):
                added.parent.rmdir()
    _systemctl("daemon-reload")


def _time(task: Task) -> str | None:
    """The time of day that the timer has, if it is a plain one: ours counts before that of the user."""
    path = _files(task)[-1]
    for file in (_addition(path), path):
        if file.exists() and (found := TIME.search(file.read_text(encoding="utf-8"))):
            return found[1]
    return None


def state(task: Task) -> TaskState:
    """How the task is doing. Raises `TarabError` without systemd."""
    if task.steady:
        return _steady_state(task)
    wanted = ("UnitFileState", "ActiveState", "NextElapseUSecRealtime", "LastTriggerUSec")
    found = _show(f"{_name(task)}.timer", wanted)
    last = _moment(found.get("LastTriggerUSec", ""))
    result = _show(f"{_name(task)}.service", ("Result", "ActiveState"))
    return TaskState(
        found.get("UnitFileState") == "enabled" or found.get("ActiveState") == "active",
        _is_own(task),
        _time(task),
        _moment(found.get("NextElapseUSecRealtime", "")),
        last,
        result.get("Result") == "success" if last and result.get("ActiveState") != "activating" else None,
    )


def _steady_state(task: Task) -> TaskState:
    found = _show(f"{_name(task)}.service", ("UnitFileState", "ActiveState", "MainPID", "Result"))
    enabled = found.get("UnitFileState") == "enabled" or found.get("ActiveState") == "active"
    pid = int(found.get("MainPID") or 0)
    return TaskState(
        enabled,
        _is_own(task),
        ok=(found.get("Result"), found.get("ActiveState")) == ("success", "active") if enabled else None,
        pids=(pid,) if pid else (),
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
    """
    Whether systemd started this command.

    systemd names the process it has started itself; everything started from that inherits the variable.
    """
    started = os.environ.get("SYSTEMD_EXEC_PID") in (str(os.getpid()), str(os.getppid()))
    return started and not (sys.stdin and sys.stdin.isatty())


def where_to_look(task: Task) -> str:
    """What tells why a steady task does not run."""
    return f"`journalctl --user -u {_name(task)}` says why"


def print_old_timer() -> None:
    """How the timer of the former `spotify-sync` is doing."""
    print("\nSystemd timer status:", flush=True)
    subprocess.run(["systemctl", "--user", "status", OLD_TIMER, "--no-pager"], check=False)

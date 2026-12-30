"""
The Task Scheduler: tasks of this user, made, asked and removed without administrator rights.

A task that the user made is never deleted. What the settings say wins all the same: it gets the time and the
command of the settings and keeps the rest, and `disable` puts back what stood there before (`own_tasks.py`).
A task that musicctl made keeps its name until it is turned off.

Something that runs all the time is started every five minutes, unless it runs: a task that begins at the
login needs an administrator on some computers, and this one also comes back when it was killed.
"""

from __future__ import annotations

import base64
import json
import os
import re
import signal
import subprocess
import sys
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

from ...errors import TarabError
from .. import former, own_tasks
from ..task import Task, TaskState
from . import processes

assert sys.platform == "win32"

SOURCE = "tarab timer"
SOURCES = (SOURCE, f"{former.NAME} timer")
ASK_SECONDS = 60
RUNS = 4
NEVER = 2000
"""The Task Scheduler says a year before this for "never"."""
CONSOLE = "conhost.exe"
"""With `--headless` it runs a program for the terminal without a window."""
OURS = re.compile(rf"(python|tarab|{former.NAME})[\w.]*\.exe")

BEGIN = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
try {
    $service = New-Object -ComObject Schedule.Service
    $service.Connect()
    $folder = $service.GetFolder('\\')
    $task = $null
    foreach ($name in $env:TARAB_FORMER_TASK, $env:TARAB_TASK) {
        try { $task = $folder.GetTask($name); break } catch [IO.FileNotFoundException] { $task = $null }
    }
"""
END = """
    exit 0
} catch {
    [Console]::Error.Write($_.Exception.Message)
    exit 1
}
"""
"""Without `exit 0`, a name that was looked for and not found can make PowerShell end with 1."""
SHOW = """
    if ($task) {
        @{
            xml = $task.Xml; enabled = $task.Enabled; state = $task.State; result = $task.LastTaskResult
            next = $task.NextRunTime.ToString('s'); last = $task.LastRunTime.ToString('s')
            pids = @($task.GetInstances(0) | ForEach-Object { $_.EnginePID })
        } | ConvertTo-Json -Compress
    }
"""
CREATE = "$task = $folder.RegisterTask($name, [Console]::In.ReadToEnd(), 6, $null, $null, 3)\n"
RUN = """
    if ($task.State -ne 4) { [void]$task.Run($null) }
    foreach ($i in 1..50) { if ($task.State -eq 4) { break }; Start-Sleep -Milliseconds 100 }
"""
STOP = "$task.Stop(0)\n"
TURN_OFF = "$task.Enabled = $false\n"
DELETE = "$task.Stop(0); $folder.DeleteTask($name, 0)\n"


@dataclass(frozen=True)
class _Known:
    """What the Task Scheduler says of a task."""

    xml: str = ""
    enabled: bool = False
    state: int = 0
    result: int = 0
    next: str = ""
    last: str = ""
    pids: list[int] = field(default_factory=list)

    @property
    def own(self) -> bool:
        """The user made it."""
        return bool(self.xml) and not any(f"<Source>{it}</Source>" in self.xml for it in SOURCES)

    @property
    def at(self) -> str | None:
        """The time of day that it is set to, if it is a plain one."""
        if "<RandomDelay>" in self.xml or "<ScheduleByDay>" not in self.xml:
            return None
        found = re.search(r"<StartBoundary>[^<]*T(\d\d:\d\d):00", self.xml)
        return found[1] if found else None


def _ask(task: Task, script: str, text: str = "") -> str:
    """What the PowerShell `script` prints about `task`. Raises `TarabError` when it fails."""
    shell = Path(os.environ["SYSTEMROOT"], "System32/WindowsPowerShell/v1.0/powershell.exe")
    code = base64.b64encode((BEGIN + script + END).encode("utf-16-le")).decode()
    try:
        done = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-EncodedCommand", code],
            input=text,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=ASK_SECONDS,
            env=os.environ | {"TARAB_TASK": task.name, "TARAB_FORMER_TASK": former.unit(task.name)},
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TarabError(f"The Task Scheduler does not answer: {exc}") from exc
    if done.returncode != 0:
        raise TarabError(f"The Task Scheduler refused: {done.stderr.strip() or done.returncode}")
    return done.stdout


def _known(task: Task) -> _Known:
    said = _ask(task, SHOW).strip()
    values: dict[str, Any] = json.loads(said) if said else {}
    return _Known(**values)


def _arguments(task: Task) -> str:
    """What `CONSOLE` is told."""
    return subprocess.list2cmdline(["--headless", *task.program, *task.arguments])


def _xml(task: Task, at: str | None) -> str:
    """The task, in ASCII: so no code page on the way matters."""
    if task.steady:
        start = "<Repetition><Interval>PT5M</Interval></Repetition><StartBoundary>2025-01-01T00:00:00"
        trigger = f"<TimeTrigger>{start}</StartBoundary></TimeTrigger>"
    else:
        delay = "" if at else f"<RandomDelay>PT{task.delay.upper()}</RandomDelay>"
        trigger = (
            f"<CalendarTrigger><StartBoundary>2025-01-01T{at or '00:00'}:00</StartBoundary>{delay}"
            "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>"
        )
    text = f"""<Task version="1.3" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
<RegistrationInfo><Source>{SOURCE}</Source><Description>{escape(task.description, quote=False)}</Description></RegistrationInfo>
<Triggers>{trigger}</Triggers>
<Principals><Principal id="User"><LogonType>InteractiveToken</LogonType></Principal></Principals>
<Settings>
<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
<StartWhenAvailable>true</StartWhenAvailable>
<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
</Settings>
<Actions><Exec><Command>{CONSOLE}</Command><Arguments>{escape(_arguments(task), quote=False)}</Arguments></Exec></Actions>
</Task>"""
    return text.encode("ascii", "xmlcharrefreplace").decode()


def enable(task: Task, at: str | None) -> None:
    """
    Turn a task on.

    Args:
        at: Time of day, `HH:MM` (default: the present one, else soon after midnight).

    Raises:
        TarabError: If the Task Scheduler does not do it.
    """
    now = _known(task)
    text = own_tasks.changed(now.xml, at, CONSOLE, _arguments(task)) if now.own else _xml(task, at or now.at)
    _ask(task, CREATE + (RUN if task.steady else ""), text)


def restart(task: Task) -> None:
    """End a steady task and start it again. Raises `TarabError` if the Task Scheduler does not do it."""
    disable(task)
    enable(task, None)


def disable(task: Task) -> None:
    """
    Turn a task off, and remove it if Tarab made it, else put it back as it was. Raises `TarabError` if Windows refuses.

    Only the console ends with the task, so the programs are ended here.
    """
    now = _known(task)
    if not now.xml:
        return
    programs = [pid for console in now.pids for pid in _inside(console)]
    if now.own:
        before = own_tasks.before(now.xml)
        _ask(task, STOP + (CREATE if before else "") + TURN_OFF, before)
    else:
        _ask(task, DELETE)
    for pid in programs:
        with suppress(OSError):
            os.kill(pid, signal.SIGTERM)


def state(task: Task) -> TaskState:
    """How the task is doing. Raises `TarabError` when Windows does not say it."""
    now = _known(task)
    if task.steady:
        ok = now.state == RUNS if now.enabled else None
        inside = _inside(now.pids[0]) if now.pids else []
        return TaskState(now.enabled, now.own, ok=ok, pids=tuple(inside))
    last = _moment(now.last)
    ok = now.result == 0 if last and now.state != RUNS else None
    return TaskState(now.enabled, now.own, now.at, _moment(now.next), last, ok)


def _moment(text: str) -> str | None:
    """A time of this computer as ISO 8601."""
    if not text or int(text[:4]) < NEVER:
        return None
    return datetime.fromisoformat(text).astimezone().isoformat()


def _inside(console: int) -> list[int]:
    """What runs in the console of a task: the `.exe` of Tarab, the Python that it starts, and so on."""
    children = {parent: child for child, (parent, _name) in processes.parents().items()}
    found = []
    while (console := children.pop(console, 0)) != 0:
        found.append(console)
    return found


def started_by_timer() -> bool:
    """Whether a task started this command: then it is in a console without a window."""
    known, pid = processes.parents(), os.getpid()
    while pid in known and OURS.fullmatch(known[pid][1]):
        pid = known[pid][0]
    return pid in known and known[pid][1] == CONSOLE


def where_to_look(task: Task) -> str:
    """What tells why a steady task does not run."""
    return f"`tarab {' '.join(task.arguments)}` in a terminal says why"


def print_old_timer() -> None:
    """The former `spotify-sync` never ran here."""

"""A task that the user made in the Task Scheduler of Windows: with the time and command of the settings, and as it was before."""

from __future__ import annotations

import base64
from xml.etree import ElementTree

from .former import NAME as FORMER

SPACE = "http://schemas.microsoft.com/windows/2004/02/mit/task"
KEPT = "Tarab keeps the task as it was: "
"""In the data of a task, where Windows does not look; its XML in base64 follows."""
KEPT_BEFORE = f"{FORMER} keeps the task as it was: "


def _tag(name: str) -> str:
    return f"{{{SPACE}}}{name}"


def _child(parent: ElementTree.Element, name: str) -> ElementTree.Element:
    """The child with this name, made if there is none."""
    found = parent.find(_tag(name))
    return ElementTree.SubElement(parent, _tag(name)) if found is None else found


def _without_declaration(xml: str) -> str:
    """The XML without its first line, which says UTF-16 also when the text was decoded already."""
    return xml[xml.index("<Task") :]


def _parsed(xml: str) -> ElementTree.Element:
    return ElementTree.fromstring(_without_declaration(xml))


def changed(xml: str, at: str | None, program: str, arguments: str) -> str:
    """The task `xml` turned on, with this command and, unless `at` is None, this time of day."""
    task = _parsed(xml)
    if not before(xml):
        _child(task, "Data").text = KEPT + base64.b64encode(xml.encode()).decode()
    _child(_child(task, "Settings"), "Enabled").text = "true"
    actions = _child(task, "Actions")
    for action in list(actions):
        actions.remove(action)
    command = ElementTree.SubElement(actions, _tag("Exec"))
    ElementTree.SubElement(command, _tag("Command")).text = program
    ElementTree.SubElement(command, _tag("Arguments")).text = arguments
    if at is not None:
        _set_time(_child(task, "Triggers"), at)
    ElementTree.register_namespace("", SPACE)
    text: bytes = ElementTree.tostring(task, encoding="us-ascii")
    return text.decode()


def _set_time(triggers: ElementTree.Element, at: str) -> None:
    """Let the daily trigger begin at `at`; there is one afterwards."""
    daily = next((t for t in triggers if t.find(_tag("ScheduleByDay")) is not None), None)
    if daily is None:
        daily = ElementTree.SubElement(triggers, _tag("CalendarTrigger"))
        ElementTree.SubElement(daily, _tag("StartBoundary")).text = "2025-01-01T00:00:00"
        ElementTree.SubElement(_child(daily, "ScheduleByDay"), _tag("DaysInterval")).text = "1"
    if (delay := daily.find(_tag("RandomDelay"))) is not None:
        daily.remove(delay)
    start = _child(daily, "StartBoundary")
    start.text = f"{(start.text or '')[:10]}T{at}:00"


def before(xml: str) -> str:
    """The task as the user made it ("" if Tarab did not change it), in ASCII."""
    data = _parsed(xml).findtext(_tag("Data")) or ""
    if not data.startswith((KEPT, KEPT_BEFORE)):
        return ""
    kept = base64.b64decode(data.removeprefix(KEPT).removeprefix(KEPT_BEFORE)).decode()
    return _without_declaration(kept).encode("ascii", "xmlcharrefreplace").decode()

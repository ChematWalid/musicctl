"""What musicctl changes of a task that the user made on Windows, and how that is taken back."""

from __future__ import annotations

import re

from musicctl.formats.xspf import XSPFFormat
from musicctl.platform.own_tasks import before, changed

THEIRS = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Author>Zoë</Author></RegistrationInfo>
  <Triggers>{trigger}</Triggers>
  <Settings><Enabled>false</Enabled><WakeToRun>true</WakeToRun></Settings>
  <Actions Context="Author"><Exec><Command>mine.cmd</Command></Exec></Actions>
</Task>"""
DAILY = (
    "<CalendarTrigger><StartBoundary>2026-03-04T05:00:00</StartBoundary><RandomDelay>PT5M</RandomDelay>"
    "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>"
)


def test_it_gets_the_time_and_the_command_and_keeps_the_rest() -> None:
    new = changed(THEIRS.format(trigger=DAILY), "07:30", "conhost.exe", '--headless "a & b"')
    assert "<StartBoundary>2026-03-04T07:30:00</StartBoundary>" in new and "RandomDelay" not in new
    assert "<Command>conhost.exe</Command>" in new and "a &amp; b" in new and "mine.cmd" not in new
    assert "<WakeToRun>true</WakeToRun>" in new and "<Enabled>true</Enabled>" in new
    assert new.isascii() and "Zo&#235;" in new and new.startswith("<Task ")


def test_a_playlist_written_before_does_not_change_how_a_task_is_written() -> None:
    XSPFFormat().render("Mix", [])
    assert changed(THEIRS.format(trigger=DAILY), "07:30", "a", "b").startswith("<Task ")


def test_without_a_time_its_own_stays_and_without_a_daily_trigger_it_gets_one() -> None:
    assert "T05:00:00" in changed(THEIRS.format(trigger=DAILY), None, "a", "b")
    logon = "<LogonTrigger><Enabled>true</Enabled></LogonTrigger>"
    new = changed(THEIRS.format(trigger=logon), "07:30", "a", "b")
    assert "<LogonTrigger>" in new and "T07:30:00" in new and "<DaysInterval>1<" in new


def test_the_first_one_is_put_back_however_often_it_was_changed() -> None:
    theirs = THEIRS.format(trigger=DAILY)
    assert before(theirs) == ""
    once = changed(theirs, "07:30", "a", "b")
    twice = changed(once, "08:15", "a", "b")
    old = re.sub(r"^<\?xml.*\n", "", theirs).replace("ë", "&#235;")
    assert before(once) == before(twice) == old and "T08:15:00" in twice

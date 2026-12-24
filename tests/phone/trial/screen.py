"""The screen of an Android device through `adb`: what is on it, touching and typing."""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from tests.phone.trial.nobody import AS_STARTED

ADB = shutil.which("adb") or "adb"
DUMP = "/sdcard/window.xml"
PATIENCE = 60.0
TOP, BOTTOM = 300, 1900
"""Between the bar at the top and the player."""
PAGES = 12


@dataclass(frozen=True)
class Thing:
    """Something on the screen."""

    ident: str
    text: str
    says: str
    area: tuple[int, int, int, int]

    @property
    def middle(self) -> tuple[int, int]:
        left, top, right, bottom = self.area
        return (left + right) // 2, (top + bottom) // 2


def adb(*words: str) -> bytes:
    return subprocess.run([ADB, *words], check=True, capture_output=True, timeout=120, env=AS_STARTED).stdout


class Screen:
    """Of the only device there is."""

    def __init__(self, pictures: Path) -> None:
        self._pictures = pictures
        pictures.mkdir(parents=True, exist_ok=True)
        self._taken = 0

    def things(self) -> list[Thing]:
        """All that is there now; nothing while it moves."""
        done = subprocess.run(
            [ADB, "shell", "uiautomator", "dump", DUMP], capture_output=True, check=False, env=AS_STARTED
        )
        if b"dumped to" not in done.stdout + done.stderr:
            return []
        root = ElementTree.fromstring(adb("exec-out", "cat", DUMP))
        return [
            Thing(
                node.get("resource-id", "").rpartition("/")[2],
                node.get("text", ""),
                node.get("content-desc", ""),
                _area(node.get("bounds", "")),
            )
            for node in root.iter("node")
        ]

    def find(self, name: str) -> Thing | None:
        """What has `name` as its id, its text or its description."""
        return next((t for t in self.things() if name in (t.ident, t.text, t.says)), None)

    def wait(self, name: str, patience: float = PATIENCE) -> Thing:
        """The same, once it is there."""
        return until(lambda: self.find(name), f"{name!r} on the screen", patience)

    def scroll_to(self, name: str) -> None:
        """Down, until `name` can be touched: at the edge, something else may lie over it."""
        for _ in range(PAGES):
            thing = self.find(name)
            if thing and TOP < thing.middle[1] < BOTTOM:
                return
            adb("shell", "input", "swipe", "540", "1500", "540", "800", "400")
            time.sleep(1.0)
        raise AssertionError(f"There was no {name!r} further down.")

    def tap(self, name: str) -> None:
        self.tap_at(*self.wait(name).middle)

    def tap_at(self, x: int, y: int) -> None:
        adb("shell", "input", "tap", str(x), str(y))
        time.sleep(1.0)

    def type(self, name: str, text: str) -> None:
        self.tap(name)
        adb("shell", "input", "text", text)

    def back(self) -> None:
        adb("shell", "input", "keyevent", "BACK")
        time.sleep(1.0)

    def picture(self, name: str) -> None:
        self._taken += 1
        path = self._pictures / f"{self._taken:02d}-{name}.png"
        path.write_bytes(adb("exec-out", "screencap", "-p"))


def plays(title: str) -> bool:
    """Whether a song with this title plays now, as Android itself says it."""
    said = adb("shell", "dumpsys", "media_session").decode("utf-8", "replace")
    return f"description={title}," in said and "state=PLAYING" in said


def until[T](found: Callable[[], T | None], what: str, patience: float = PATIENCE) -> T:
    """What `found` gives, once that is something."""
    deadline = time.monotonic() + patience
    while not (result := found()):
        assert time.monotonic() < deadline, f"There was no {what}."
        time.sleep(1.0)
    return result


def _area(bounds: str) -> tuple[int, int, int, int]:
    left, top, right, bottom = map(int, re.findall(r"-?\d+", bounds)) if bounds else (0, 0, 0, 0)
    return left, top, right, bottom

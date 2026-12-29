"""Clicks through the real GUI on a virtual screen of Linux with a real mouse, and keeps a picture of each page.

It finds what it clicks on by its name, as a screen reader does. Somebody without songs, plays, logins and programs goes
the ways of `new_user.json`, which are the same on Windows: none of them may show an error. Another new user goes from the first start to a song that
plays, and closes the GUI. Somebody with a library looks at each page, and the GUI is killed. No server may be left.
It only runs in the CI: `.github/workflows/gui-linux.yml` has the programs that it needs.

Usage: python3 linux.py GUI HOME CONFIG PICTURES
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, NamedTuple

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib  # noqa: E402

PATIENCE = 60
"""Seconds until something has to be there."""
SETTLE = 2
"""Seconds for covers and movements."""
SERVER = "serve --port 0 --with-stdin"
ACCESSIBLE = (
    "gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus "
    "--method org.freedesktop.DBus.Properties.Set org.a11y.Status IsEnabled <true>"
)
"""Tells programs that a screen reader is there."""
TOUR = Path(__file__).with_name("new_user.json")
KEYS = {"enter": "Return"}
"""The names of `TOUR`, and those of xdotool."""
ERROR = "notification"
"""The role of the red boxes, which only stand for what went wrong. Short messages have another."""
PAGES = {
    "Home": "Good *",
    "Playlists": "New playlist",
    "Discover": "Each day",
    "Statistics": "Most played",
    "Query": "Examples",
    "Sync and services": "Push and pull",
    "Maintenance": "Duplicates",
    "Activity": "From timers",
}
"""The entries of the sidebar that nothing else opens, each with what is only on its page."""
SETTINGS = Path(__file__).with_name("settings.json")
"""The groups of the settings, each with what is only there. A test of the GUI goes through them too."""


def run(*command: str) -> str:
    """The output of `command`, which has to succeed."""
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def wait_for[T](what: str, look: Callable[[], T | None]) -> T:
    """What `look` finds in the end. Raises `TimeoutError` when it finds nothing."""
    end = time.monotonic() + PATIENCE
    while time.monotonic() < end:
        if found := look():
            return found
        time.sleep(0.2)
    raise TimeoutError(f"Not there after {PATIENCE} s: {what}")


def answers(*command: str) -> bool:
    """Whether `command` succeeds."""
    return subprocess.run(command, capture_output=True, check=False).returncode == 0


def servers() -> str:
    """The servers that GUIs started."""
    return subprocess.run(["pgrep", "-af", "--", SERVER], capture_output=True, text=True, check=False).stdout


class Place(NamedTuple):
    """Where something is on the screen."""

    x: int
    y: int
    width: int
    height: int

    def within(self, edge: Place | None) -> Place:
        """The part that `edge` does not cut off, such as a list that is scrolled; all of it, if nothing is left."""
        if edge is None or edge.width <= 0 or edge.height <= 0:
            return self
        left, top = max(self.x, edge.x), max(self.y, edge.y)
        right = min(self.x + self.width, edge.x + edge.width)
        bottom = min(self.y + self.height, edge.y + edge.height)
        return Place(left, top, right - left, bottom - top) if right > left and bottom > top else self


def everything() -> Iterator[tuple[str, str, Place]]:
    """What can be used now in all programs: its name, its role and the part of it that is seen."""
    waiting: list[tuple[Any, Place | None]] = [(Atspi.get_desktop(0), None)]
    while waiting:
        node, edge = waiting.pop()
        try:
            node.clear_cache()
            states = node.get_state_set()
            found = (
                node.get_extents(Atspi.CoordType.SCREEN) if edge or node.get_role_name() == "frame" else None
            )
            place = (
                Place(found.x, found.y, found.width, found.height).within(edge)
                if found
                else Place(0, 0, 0, 0)
            )
            if states.contains(Atspi.StateType.SHOWING) and states.contains(Atspi.StateType.SENSITIVE):
                yield node.get_name() or "", node.get_role_name(), place
            waiting += [
                (child, place if place.width > 0 else edge)
                for i in range(node.get_child_count())
                if (child := node.get_child_at_index(i))
            ]
        except GLib.Error:
            continue


class Gui:
    """A GUI that runs, as the user sees it."""

    def __init__(self, process: Any, pictures: Path) -> None:
        self.process = process
        self.pictures = pictures

    def _find(self, name: str, role: str) -> Any:
        if self.process.poll() is not None:
            raise RuntimeError(f"The GUI ended with {self.process.returncode} before: {name}")
        places = [
            place
            for known, is_a, place in everything()
            if fnmatchcase(known, name) and fnmatchcase(is_a, role) and place.width > 0
        ]
        return min(places, key=lambda place: place.y, default=None)

    def shows(self, name: str, role: str = "*") -> Any:
        """The place of the topmost thing with this name and role, once it is there; `*` is any text."""
        try:
            return wait_for(name, lambda: self._find(name, role))
        except TimeoutError:
            self.keep("failed")
            print("There is:", sorted({(known, role) for known, role, _ in everything() if known}))
            raise

    def click(self, name: str, role: str = "*") -> None:
        """Presses the mouse on it."""
        place = self.shows(name, role)
        x, y = place.x + place.width // 2, place.y + place.height // 2
        run("xdotool", "mousemove", str(x), str(y), "sleep", "0.2", "click", "1")
        print("clicked:", name)

    def type(self, text: str) -> None:
        """Types `text` into what has the keyboard."""
        run("xdotool", "sleep", "0.3", "type", text)

    def press(self, key: str) -> None:
        """Presses one of `KEYS`."""
        run("xdotool", "key", KEYS[key])

    def keep(self, name: str) -> None:
        """Saves a picture once nothing moves."""
        time.sleep(SETTLE)
        run("import", "-window", "root", str(self.pictures / f"{name}.png"))

    def keep_without_error(self, name: str) -> None:
        """The same, of a page where nothing may have gone wrong."""
        self.keep(name)
        if errors := [text for text, role, _ in everything() if role == ERROR]:
            raise RuntimeError(f"{name} shows an error to somebody who only began: {errors}")

    def close(self, *, plays: bool = False) -> None:
        """Closes it, as people do. It asks about music that plays."""
        run("xdotool", "key", "alt+F4")
        if plays:
            self.click("Stop the music")
        if code := self.process.wait(PATIENCE):
            raise RuntimeError(f"The GUI closed with {code}")

    def go(self, steps: list[list[str]]) -> None:
        """Does the `steps` of a part of `TOUR`."""
        ways: dict[str, Callable[..., object]] = {
            "click": self.click,
            "shows": self.shows,
            "type": self.type,
            "key": self.press,
            "keep": self.keep_without_error,
            "picture": self.keep,
        }
        for what, *arguments in steps:
            ways[what](*arguments)


def user_with(home: Path) -> dict[str, str]:
    """The environment of a user who lives in `home`."""
    known = {name: value for name, value in os.environ.items() if not name.startswith("XDG_")}
    return known | {"HOME": str(home)}


@contextmanager
def opened(pictures: Path, home: Path, *command: str) -> Iterator[Gui]:
    """A GUI with a server of its own. At the end it is killed if it still runs, and the server has to go."""
    with subprocess.Popen(command, env=user_with(home)) as process:
        try:
            yield Gui(process, pictures)
            if process.poll() is None and not servers():
                raise RuntimeError("The GUI has no server of its own: the end shows nothing")
        finally:
            process.kill()
    wait_for("the end of the server", lambda: not servers())


def new_user(gui: Gui, home: Path) -> None:
    """From the first start to a song that plays; then the GUI is closed, as people do."""
    gui.shows("Welcome to musicctl")
    gui.keep("new-1-welcome")
    gui.click("Set up")
    gui.click("Use this folder")
    gui.shows("Your songs are in*")
    gui.keep("new-2-folder")
    gui.click("Next")
    gui.click("Take the songs in*")
    gui.click("Add 20 songs")
    gui.shows("20 songs added.")
    gui.keep("new-3-songs")
    gui.click("Next")
    gui.shows("mpv: found")
    gui.keep("new-4-programs")
    gui.click("Next")
    gui.shows("Your playlists")
    gui.click("Next")
    gui.shows("What do you like?")
    gui.click("Next")
    gui.shows("Your choice")
    gui.click("Next")
    gui.click("Play something")
    gui.shows("Pause")
    gui.keep("new-5-playing")
    player = subprocess.run(
        ["musicctl", "--json", "player"], env=user_with(home), capture_output=True, check=True
    )
    if (state := json.loads(player.stdout)["data"]["state"]) != "playing":
        raise RuntimeError(f"The player is {state}")
    gui.close(plays=True)


def with_library(gui: Gui) -> None:
    """Looks at each page and plays a song; the GUI is still open then."""
    gui.shows("Evening")
    gui.keep("library-1-home")
    gui.click("Library")
    gui.shows("Seven Windows")
    gui.keep("library-2-songs")
    run("xdotool", "key", "ctrl+f", "sleep", "0.5", "type", "glass")
    gui.shows("6 results for*")
    gui.keep("library-3-search")
    gui.click("Evening")
    gui.shows("8 songs*")
    gui.keep("library-4-playlist")
    gui.click("Play")
    gui.shows("Pause")
    gui.keep("library-5-playing")
    gui.click("Tools")
    for page, there in PAGES.items():
        gui.click(page, "link")
        gui.shows(there)
        gui.keep(f"page-{page}")
    gui.click("Settings")
    for group, there in json.loads(SETTINGS.read_text(encoding="utf-8")).items():
        gui.click(f"{group} settings", "link")
        gui.shows(there)
        gui.keep(f"settings-{group}")


def without_anything(program: str, home: Path, pictures: Path) -> None:
    """Goes `TOUR`. The GUI is closed after each part and opened again for the next."""
    home.mkdir()
    for part in json.loads(TOUR.read_text(encoding="utf-8")):
        print("Part:", part["part"])
        with opened(pictures, home, program) as gui:
            gui.go(part["steps"])
            gui.close()


@contextmanager
def desktop() -> Iterator[None]:
    """The screen, with a desktop and a screen reader."""
    run(*ACCESSIBLE.split())
    wait_for("the screen", lambda: answers("xdotool", "getdisplaygeometry"))
    with subprocess.Popen(["openbox"]) as manager:
        try:
            wait_for("the desktop", lambda: answers("xdotool", "get_num_desktops"))
            yield
        finally:
            manager.kill()


def main(program: str, home: Path, config: str, pictures: Path) -> None:
    """All of them, one after the other."""
    pictures.mkdir(parents=True, exist_ok=True)
    with desktop():
        without_anything(program, home.with_name("nobody"), pictures)
        with opened(pictures, home, program) as gui:
            new_user(gui, home)
        with opened(pictures, home, program, "--config", config) as gui:
            with_library(gui)
    print("Clicked through; no server is left.")


if __name__ == "__main__":
    if not os.environ.get("CI"):
        sys.exit("This is for the CI: it moves the mouse.")
    main(sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3], Path(sys.argv[4]).resolve())

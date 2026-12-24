"""Clicks through the real GUI on a virtual screen of Linux, with a real mouse, and keeps a picture of each page.

It finds what it clicks on by reading the screen. A new user comes first, then somebody with a library. Each GUI is
killed at the end: no server may be left. It only runs in the CI.

Usage: xvfb-run -s "-screen 0 1280x900x24" python linux.py PROGRAM CONFIG PICTURES
"""

from __future__ import annotations

import csv
import io
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

PATIENCE = 90
"""Seconds until something has to be there."""
LARGER = 2
"""Small letters are read better when they are larger."""
SERVER = "serve --port 0 --with-stdin"


def _run(*command: str) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def words(picture: Path) -> list[tuple[str, int, int]]:
    """The words on `picture` in reading order, with the middle of each."""
    large = picture.with_suffix(".large.png")
    _run("convert", str(picture), "-resize", f"{LARGER * 100}%", str(large))
    table = _run("tesseract", str(large), "-", "--psm", "11", "tsv")
    large.unlink()
    found = []
    for row in csv.DictReader(io.StringIO(table), delimiter="\t", quoting=csv.QUOTE_NONE):
        if text := (row["text"] or "").strip():
            x = int(row["left"]) + int(row["width"]) // 2
            y = int(row["top"]) + int(row["height"]) // 2
            found.append((text, x // LARGER, y // LARGER))
    return found


class Screen:
    """What the user sees."""

    def __init__(self, pictures: Path) -> None:
        self.pictures = pictures
        self.last = pictures / "last.png"

    def find(self, text: str) -> tuple[int, int] | None:
        """Where `text` is now: the middle of its first word."""
        _run("import", "-window", "root", str(self.last))
        there, wanted = words(self.last), text.split()
        for start in range(len(there)):
            if [word for word, _, _ in there[start : start + len(wanted)]] == wanted:
                return there[start][1:]
        return None

    def wait_for(self, text: str) -> tuple[int, int]:
        """Raises `TimeoutError` with all that is on the screen instead."""
        end = time.monotonic() + PATIENCE
        while time.monotonic() < end:
            if place := self.find(text):
                return place
            time.sleep(0.5)
        raise TimeoutError(f"{text!r} is not there: {' '.join(word for word, _, _ in words(self.last))}")

    def click(self, text: str) -> None:
        """Presses the mouse on `text`."""
        x, y = self.wait_for(text)
        _run("xdotool", "mousemove", str(x), str(y), "sleep", "0.2", "click", "1")

    def keep(self, name: str) -> None:
        """Saves what `find` saw last."""
        self.last.replace(self.pictures / f"{name}.png")


def servers() -> str:
    """The servers that GUIs started."""
    return subprocess.run(["pgrep", "-af", "--", SERVER], capture_output=True, text=True, check=False).stdout


@contextmanager
def gui(*command: str, home: Path) -> Iterator[None]:
    """A GUI that is killed at the end. Raises `RuntimeError` if it had no server, or leaves one."""
    known = {name: value for name, value in os.environ.items() if not name.startswith("XDG_")}
    process = subprocess.Popen(command, env=known | {"HOME": str(home)})
    try:
        yield
        if process.poll() is not None:
            raise RuntimeError(f"The GUI ended by itself with {process.returncode}")
        if not servers():
            raise RuntimeError("The GUI has no server of its own: the end cannot be tested")
    finally:
        process.kill()
        process.wait()
    end = time.monotonic() + PATIENCE
    while left := servers():
        if time.monotonic() > end:
            raise RuntimeError(f"The server is still there: {left}")
        time.sleep(0.2)


def main(program: str, config: str, pictures: Path) -> None:
    """Both users, one after the other."""
    pictures.mkdir(parents=True, exist_ok=True)
    screen = Screen(pictures)
    with tempfile.TemporaryDirectory() as empty:
        with gui(program, home=Path(empty)):
            screen.wait_for("Welcome to musicctl")
            screen.keep("new-1-welcome")
            screen.click("Set up")
            screen.wait_for("Where should your music go?")
            screen.keep("new-2-folder")
        with gui(program, "--config", config, home=Path(empty)):
            screen.wait_for("Evening")
            screen.keep("library-1-home")
            screen.click("Library")
            screen.wait_for("Seven Windows")
            screen.keep("library-2-songs")
            screen.click("Evening")
            screen.wait_for("Shuffle")
            screen.keep("library-3-playlist")
            screen.click("Settings")
            screen.wait_for("When the GUI closes")
            screen.keep("library-4-settings")
    print("Clicked through; no server is left.")


if __name__ == "__main__":
    if not os.environ.get("CI"):
        sys.exit("This is for the CI: it moves the mouse.")
    main(sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve())

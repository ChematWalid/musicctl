"""Clicks through the real GUI on a virtual screen of Linux, with a real mouse, and keeps a picture of each page.

It finds what it clicks on by reading the screen. A new user comes first and closes the GUI, then somebody with a
library, whose GUI is killed. No server may be left. It only runs in the CI.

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
    _run("convert", str(picture), "-colorspace", "gray", "-resize", f"{LARGER * 100}%", str(large))
    table = _run("tesseract", str(large), "-", "--psm", "11", "-c", "tessedit_create_tsv=1")
    large.unlink()
    found = []
    for row in csv.DictReader(io.StringIO(table), delimiter="\t", quoting=csv.QUOTE_NONE):
        if text := (row["text"] or "").strip():
            x = int(row["left"]) + int(row["width"]) // 2
            y = int(row["top"]) + int(row["height"]) // 2
            found.append((text, x // LARGER, y // LARGER))
    return found


def place_of(text: str, there: list[tuple[str, int, int]]) -> tuple[int, int] | None:
    """The first word of `text` among `there`. Spaces and capitals are not read reliably, so they do not count."""
    wanted = text.replace(" ", "").lower()
    for start, (_, x, y) in enumerate(there):
        read = ""
        for word, _, _ in there[start:]:
            read += word.lower()
            if read == wanted:
                return x, y
            if not wanted.startswith(read):
                break
    return None


class Screen:
    """What the user sees."""

    def __init__(self, pictures: Path) -> None:
        self.pictures = pictures
        self.last = pictures / "last.png"
        self.gui: subprocess.Popen[bytes] | None = None

    def find(self, text: str) -> tuple[int, int] | None:
        """Where `text` is now: the middle of its first word."""
        _run("import", "-window", "root", str(self.last))
        return place_of(text, words(self.last))

    def wait_for(self, text: str) -> tuple[int, int]:
        """Raises `TimeoutError` with all that is on the screen instead."""
        end = time.monotonic() + PATIENCE
        while time.monotonic() < end:
            if self.gui and self.gui.poll() is not None:
                raise RuntimeError(f"The GUI ended with {self.gui.returncode} before {text!r}")
            if place := self.find(text):
                return place
            time.sleep(0.5)
        raise TimeoutError(f"{text!r} is not there: {' '.join(word for word, _, _ in words(self.last))}")

    def wait_without(self, text: str) -> None:
        """Until `text` is gone."""
        end = time.monotonic() + PATIENCE
        while self.find(text):
            if time.monotonic() > end:
                raise TimeoutError(f"{text!r} is still there")
            time.sleep(0.5)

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


def wait_for_no_server() -> None:
    """Raises `RuntimeError` if one is left."""
    end = time.monotonic() + PATIENCE
    while left := servers():
        if time.monotonic() > end:
            raise RuntimeError(f"The server is still there: {left}")
        time.sleep(0.2)


@contextmanager
def gui(screen: Screen, home: Path, *command: str) -> Iterator[subprocess.Popen[bytes]]:
    """A GUI with a server of its own, which is gone at the end, as is the GUI."""
    known = {name: value for name, value in os.environ.items() if not name.startswith("XDG_")}
    with subprocess.Popen(command, env=known | {"HOME": str(home)}) as process:
        screen.gui = process
        try:
            yield process
        finally:
            process.kill()
    wait_for_no_server()


def expect_server() -> None:
    """Raises `RuntimeError` without one: then the end shows nothing."""
    if not servers():
        raise RuntimeError("The GUI has no server of its own")


def new_user(screen: Screen, home: Path, program: str) -> None:
    """Sees the guide, and closes the GUI as people do."""
    with gui(screen, home, program) as process:
        screen.wait_for("Welcome to musicctl")
        screen.keep("new-1-welcome")
        screen.click("Set up")
        screen.wait_for("Where should your music go?")
        screen.keep("new-2-folder")
        expect_server()
        _run("xdotool", "key", "alt+F4")
        if code := process.wait(PATIENCE):
            raise RuntimeError(f"The GUI closed with {code}")
        wait_for_no_server()


def with_library(screen: Screen, home: Path, program: str, config: str) -> None:
    """Goes through the pages and plays a song; then the GUI is killed."""
    with gui(screen, home, program, "--config", config):
        screen.wait_for("Running")
        screen.keep("library-1-home")
        screen.click("Library")
        screen.wait_for("Seven Windows")
        screen.keep("library-2-songs")
        _run("xdotool", "key", "ctrl+f", "sleep", "0.5", "type", "glass")
        screen.wait_for("results for")
        screen.keep("library-3-search")
        screen.click("Evening")
        screen.wait_for("23 min")
        screen.click("Harbour")
        _run("xdotool", "key", "Return")
        screen.wait_without("Nothing is playing")
        screen.keep("library-4-playing")
        screen.click("Settings")
        screen.wait_for("When the GUI closes")
        screen.keep("library-5-settings")
        expect_server()


def main(program: str, config: str, pictures: Path) -> None:
    """Both users, one after the other, on a desktop whose player makes no sound."""
    pictures.mkdir(parents=True, exist_ok=True)
    screen = Screen(pictures)
    with tempfile.TemporaryDirectory() as folder, subprocess.Popen(["openbox"]) as desktop:
        home = Path(folder)
        silent = home / ".config" / "mpv" / "mpv.conf"
        silent.parent.mkdir(parents=True)
        silent.write_text("ao=null\n", encoding="utf-8")
        try:
            new_user(screen, home, program)
            with_library(screen, home, program, config)
        finally:
            desktop.kill()
    print("Clicked through; no server is left.")


if __name__ == "__main__":
    if not os.environ.get("CI"):
        sys.exit("This is for the CI: it moves the mouse.")
    main(sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve())

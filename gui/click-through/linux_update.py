"""Updates musicctl in the real GUI on a virtual screen of Linux, as somebody does who has it from a release with uv.

A song plays all the time. First a broken file comes: the old version goes on and says why. Then the right one: the GUI
closes, and opens again as the new version. The names of the buttons are in `update.json`, for Windows too.
It only runs in the CI, as `linux.py` does.

Usage: python3 linux_update.py FILES VERSION LIBRARY HOME PICTURES

FILES is as in `packaging/try_update.py`, LIBRARY is a folder that `library.py` made, and HOME is made for the user.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging"))

from linux import PATIENCE, Gui, desktop, opened, wait_for
from releases import sha256
from set_version import version_of
from try_update import SOURCES, Computer, releases

TOUR = Path(__file__).with_name("update.json")
KEPT = ("Tracks", "Playlists")
"""What belongs to the user in LIBRARY. The rest is what musicctl remembers, such as the song that plays."""


class StartedByOthers:
    """The GUI that the update opened. Nobody here is told what it ended with."""

    returncode: int | None = None

    def __init__(self, process: int) -> None:
        self.place = Path("/proc", str(process))

    def poll(self) -> int | None:
        if not self.place.exists():
            self.returncode = 0
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        end = time.monotonic() + (timeout or PATIENCE)
        while (code := self.poll()) is None:
            if time.monotonic() > end:
                raise TimeoutError("The GUI does not close")
            time.sleep(0.2)
        return code


def processes(name: str) -> set[int]:
    """Those that run under this name."""
    found = subprocess.run(["pgrep", "-x", name], capture_output=True, text=True, check=False).stdout
    return {int(line) for line in found.split()}


def kept(library: Path, home: Path) -> dict[str, str]:
    """Each file of the user, with its contents."""
    places = [*(library / name for name in KEPT), home / ".config/musicctl"]
    files = [path for place in places for path in (place, *place.rglob("*")) if path.is_file()]
    return {str(path): sha256(path.read_bytes()) for path in files}


def new_computer(home: Path, library: Path) -> Computer:
    """A user with songs, and with a player without sound."""
    for folder, name, text in (
        ("musicctl", "config.toml", (library / "config.toml").read_text(encoding="utf-8")),
        ("mpv", "mpv.conf", "ao=null\n"),
    ):
        place = home / ".config" / folder
        place.mkdir(parents=True)
        (place / name).write_text(text, encoding="utf-8")
    return Computer(home)


def update(gui: Gui, computer: Computer, files: Path, version: str) -> Gui:
    """First with a broken file, then with the right one. Returns the GUI that is open at the end."""
    tour = json.loads(TOUR.read_text(encoding="utf-8"))
    with releases(files, version, broken=True):
        gui.go(tour["broken"])
    if gui.process.poll() is not None:
        raise RuntimeError("The GUI closed for a broken file")
    computer.has(version_of(SOURCES))
    with releases(files, version):
        gui.go(tour["update"])
        gui.process.wait(PATIENCE)
        [process] = wait_for("the GUI again", lambda: processes("musicctl-gui"))
    new = Gui(StartedByOthers(process), gui.pictures)
    new.go(tour["updated"])
    return new


def main(files: Path, version: str, library: Path, home: Path, pictures: Path) -> None:
    """Raises `RuntimeError` if the update took anything from the user."""
    pictures.mkdir(parents=True, exist_ok=True)
    computer = new_computer(home, library)
    computer.install(files, version_of(SOURCES))
    environment = computer.environment
    os.environ.clear()
    os.environ.update(environment)
    before = kept(library, home)
    with desktop(), opened(pictures, home, str(computer.gui)) as gui:
        gui.click("Evening")
        gui.click("Play")
        gui.shows("Pause")
        players = processes("mpv")
        new = update(gui, computer, files, version)
        computer.has(version)
        new.shows("Pause")
        if not players or processes("mpv") != players:
            raise RuntimeError("The music did not go on")
        if kept(library, home) != before:
            raise RuntimeError("The songs, the playlists or the settings are not the same")
        new.close(plays=True)
    print("Updated; the music went on, and everything of the user is the same.")


if __name__ == "__main__":
    if not os.environ.get("CI"):
        sys.exit("This is for the CI: it moves the mouse.")
    _, dist, new_version, *places = sys.argv
    main(Path(dist).resolve(), new_version, *(Path(it).resolve() for it in places))

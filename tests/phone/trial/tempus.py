"""
Tempus in an Android emulator, against the server for the phone: login, a playlist, a song to its end.

Usage: python -m tests.phone.trial.tempus APK FOLDER_FOR_PICTURES
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.history.phone import PHONE
from tests.phone.asking import PASSWORD, USER
from tests.phone.trial.noting import Notes, noting_server
from tests.phone.trial.screen import Screen, adb, plays, until

APP = "com.eddyizm.degoogled.tempus"
HOST = "10.0.2.2"
"""What the emulator calls 127.0.0.1 of this computer."""
SERVER, PLAYLIST = "Trial", "Evening"
FIRST, SECOND = "First Light", "Long Way Down"
LIKED = "Amber Field - First Light.mp3"
JUMPS = 5
"""Of some seconds each: further than what is loaded already."""
SMALL_PLAYER, HEART = (250, 1970), (910, 1432)
"""Their places on a Pixel 6: nothing on the screen can be asked for while a song moves its bar."""


def log_in(screen: Screen, port: int) -> None:
    screen.tap("new_login_button")
    screen.picture("server")
    screen.type("server_name_field", SERVER)
    screen.type("server_user_field", USER)
    screen.type("server_password_field", PASSWORD)
    screen.type("server_public_url_field", f"http://{HOST}:{port}")
    screen.back()
    screen.picture("server-filled")
    screen.tap("createOrUpdateButton")
    screen.picture("server-created")
    screen.back()
    screen.tap(SERVER)


def play(screen: Screen, notes: Notes) -> None:
    screen.tap("Library")
    screen.picture("library")
    screen.scroll_to(PLAYLIST)
    screen.picture("playlists")
    screen.tap(PLAYLIST)
    screen.wait(FIRST)
    screen.picture("playlist")
    screen.tap(FIRST)
    until(lambda: notes.asked("stream"), "request for a song")
    screen.picture("plays")


def hear_the_end(screen: Screen, notes: Notes, cfg: MusicConfig) -> None:
    """Jump, let the song run out, and see that the next one plays that the first one counted once, and is liked."""
    until(lambda: plays(FIRST), "first song that plays")
    for _ in range(JUMPS):
        adb("shell", "cmd", "media_session", "dispatch", "fast-forward")
    screen.tap_at(*SMALL_PLAYER)
    screen.tap_at(*HEART)
    screen.picture("player")
    until(lambda: plays(SECOND), "second song that plays after the first", 240)
    screen.picture("next-song")
    until(lambda: PHONE.plays(cfg), "play that the app told")
    told = [play.title for play in PHONE.plays(cfg)]
    liked = [entry.filename for entry in open_app(cfg).store.load("Liked")] if notes.asked("star") else []
    print("Counted:", told, "Liked:", liked)
    jumps = [file for file in notes.files if file[1] > 0 and file[2] == file[3]]
    print("Jumps:", jumps)
    assert told == [FIRST] and liked == [LIKED]
    assert jumps, "It never asked for a part."


def main(apk: str, pictures: str) -> None:
    screen = Screen(Path(pictures))
    adb("install", "-g", apk)
    with noting_server(Path(tempfile.mkdtemp()) / "library") as (port, notes, cfg):
        try:
            adb("shell", "monkey", "-p", APP, "-c", "android.intent.category.LAUNCHER", "1")
            screen.wait("alertTitle", 120)
            screen.picture("battery")
            screen.tap("Don't ask again")
            log_in(screen, port)
            until(lambda: notes.asked("getPlaylists"), "request for the playlists")
            screen.wait("Library")
            screen.picture("home")
            play(screen, notes)
            hear_the_end(screen, notes, cfg)
        finally:
            screen.picture("last")
            Path(pictures, "things.txt").write_text("\n".join(map(str, screen.things())), encoding="utf-8")
            Path(pictures, "asked.txt").write_text("\n".join(notes.lines), encoding="utf-8")
            Path(pictures, "session.txt").write_bytes(adb("shell", "dumpsys", "media_session"))
            Path(pictures, "log.txt").write_bytes(adb("logcat", "-d", "-t", "1500"))
            print("\n".join(notes.lines))


if __name__ == "__main__":
    main(*sys.argv[1:])

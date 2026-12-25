"""What depends on the operating system."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from musicctl.commands.config_cmd import example_text
from musicctl.core import fsutil
from musicctl.core.jobs import Job, JobCancelled, Popen
from musicctl.core.lock import library_lock, lock_holder
from musicctl.errors import FileInUseError
from musicctl.language import lexer
from musicctl.language.syntax import Source, Word
from musicctl.platform import files, folders, links, processes, writing
from musicctl.platform.windows import names as windows_names
from musicctl.platform.windows import programs as windows_programs
from tests.conftest import on_linux, wait_for

on_windows = pytest.mark.skipif(sys.platform != "win32", reason="what only Windows does")


@pytest.mark.parametrize(
    ("name", "usable"),
    [
        ("CON", "CON_"),
        ("con.mp3", "con_.mp3"),
        ("Nul .tar.gz", "Nul_.tar.gz"),
        ("COM1.m3u8", "COM1_.m3u8"),
        ("LPT\u00b9", "LPT\u00b9_"),
        ("Console.mp3", "Console.mp3"),
        ("COM10", "COM10"),
        ("Aux Champs - Joe.mp3", "Aux Champs - Joe.mp3"),
    ],
)
def test_names_of_devices_are_changed_on_windows(name: str, usable: str) -> None:
    assert windows_names.usable(name) == usable
    assert windows_names.allowed(name) == (name == usable) and windows_names.allowed(usable)


@pytest.mark.parametrize("name", ["Mr.", "a ", "a:b", "what?", 'a"b', "a|b"])
def test_what_windows_changes_or_refuses_is_not_allowed(name: str) -> None:
    assert not windows_names.allowed(name)


def test_case_makes_no_other_file_on_windows() -> None:
    assert windows_names.same_file("Été - A.mp3") == windows_names.same_file("éTÉ - a.MP3")


def test_paths_of_windows_need_no_quotes_in_a_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lexer, "escapes", windows_programs.escapes)
    text = r'C:\Music\new.csv "D:\My Mix\a.csv" C:\Music\ \| x'
    read, pos = lexer.Lexer(Source(text)), 0
    found = []
    while (token := read.word(pos)).kind == "word":
        assert isinstance(token.value, Word)
        found.append(token.value.text)
        pos = token.end
    assert found == [r"C:\Music\new.csv", r"D:\My Mix\a.csv", "C:\\Music\\", "|", "x"]


def test_the_example_config_names_the_folders_of_this_computer() -> None:
    text = example_text()
    paths = tomllib.loads(text)["paths"]
    assert (paths["tracks_dir"], paths["playlists_dir"]) == (folders.TRACKS, folders.PLAYLISTS)
    assert sys.platform != "win32" or not re.search(r"~/(\.local/state|\.config)/musicctl", text)


def test_a_process_is_the_same_until_it_ends() -> None:
    with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as child:
        known = processes.identity(child.pid)
        assert known and known == processes.identity(child.pid) != processes.identity(os.getpid())
        assert int(known.split()[1]) == child.pid
    assert processes.identity(child.pid) == ""


def test_the_holder_of_a_lock_is_known(tmp_path: Path) -> None:
    assert lock_holder(tmp_path, "a.lock") is None
    with library_lock(tmp_path, filename="a.lock"):
        assert lock_holder(tmp_path, "a.lock") == os.getpid()
        assert (tmp_path / "a.lock").read_text(encoding="utf-8") == str(os.getpid())
    assert lock_holder(tmp_path, "a.lock") is None


STARTS_ANOTHER = """
import pathlib, subprocess, sys, time
folder = pathlib.Path(sys.argv[1])
(folder / "done.mp3").write_text("x")
writing = "import sys, time; f = open(sys.argv[1], 'w'); print('open', flush=True); time.sleep(600)"
subprocess.Popen([sys.executable, "-c", writing, str(folder / "half.mp3")])
time.sleep(600)
"""


def test_a_cancelled_program_ends_with_what_it_started_and_leaves_no_half_file(tmp_path: Path) -> None:
    (tmp_path / "old.mp3").write_text("x", encoding="utf-8")
    job = Job()
    output: list[str] = []
    with job.active():
        child = Popen([sys.executable, "-c", STARTS_ANOTHER, str(tmp_path)], tmp_path, stdout=subprocess.PIPE)

    def read() -> None:
        """Reading ends when nobody can write any more."""
        assert child.stdout
        output.extend(child.stdout)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    wait_for((tmp_path / "half.mp3").exists, lambda: child.poll() is None)
    wait_for((tmp_path / "done.mp3").exists)
    time.sleep(0.2)
    job.cancel()
    reader.join(timeout=30)
    assert not reader.is_alive(), "the second program goes on"
    with pytest.raises(JobCancelled):
        child.wait()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["done.mp3", "old.mp3"]


@on_windows
def test_a_file_that_is_open_for_a_moment_is_replaced_and_deleted(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    changes: list[Callable[[], None]] = [
        lambda: fsutil.atomic_write_text(path, "new"),
        lambda: files.remove(path),
    ]
    for change in changes:
        path.write_text("old", encoding="utf-8")
        reader = path.open(encoding="utf-8")
        threading.Timer(0.3, reader.close).start()
        change()
    assert not path.exists()


@on_windows
def test_a_file_that_stays_open_is_a_clear_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from musicctl.platform.windows import files as windows_files

    monkeypatch.setattr(windows_files, "WAIT_SECONDS", 0.1)
    path = tmp_path / "a.txt"
    path.write_text("old", encoding="utf-8")
    with path.open(encoding="utf-8"), pytest.raises(FileInUseError, match="another program has it open"):
        fsutil.atomic_write_text(path, "new")
    assert path.read_text(encoding="utf-8") == "old"


@on_windows
def test_without_any_links_only_the_folder_stays_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(*_: Any, **__: Any) -> None:
        raise OSError(22, "not allowed", None, 1314)

    song = tmp_path / "a.mp3"
    song.write_bytes(b"x")
    monkeypatch.setattr(os, "link", refuse)
    monkeypatch.setattr(os, "symlink", refuse)
    assert not fsutil.ensure_link(song, tmp_path / "Mix" / "a.mp3", "hardlink")
    assert not fsutil.ensure_link(song, tmp_path / "Mix" / "b.mp3", "hardlink")
    assert not links.can_link(song, tmp_path / "Mix")
    assert caplog.text.count("folders of playlists stay empty") == 1


BOTH = [
    ("Mix", "Mix"),
    ("-p", "-p"),
    (r"C:\Music\a.mp3", r"C:\Music\a.mp3"),
    ("https://www.youtube.com/watch?v=abc", '"https://www.youtube.com/watch?v=abc"'),
    ("--artist=Juno Reed", '"--artist=Juno Reed"'),
    ("--title=A.B", '"--title=A.B"'),
    ("A&B", '"A&B"'),
    ("A, B", '"A, B"'),
    ("a|b<c>d^e", '"a|b<c>d^e"'),
    ("Don't (Go);", '"Don\'t (Go);"'),
    ("Rock \u2019n\u2019 Roll", '"Rock \u2019n\u2019 Roll"'),
    ("100% of it 5%", '"100% of it 5%"'),
    ("@home", '"@home"'),
    ("#1 {x}", '"#1 {x}"'),
    ("My Mix\\", '"My Mix\\\\"'),
    ("--title=\u0628\u062d\u0631", "--title=\u0628\u062d\u0631"),
]
POWERSHELL = [
    ("Ke$ha", "'Ke$ha'"),
    ("a `b", "'a `b'"),
    ('The "Tide" Song', "'The \\\"Tide\\\" Song'"),
    ("The \u201cTide\u201d Song", "'The \u201cTide\u201d Song'"),
    ("Don't $top", "'Don''t $top'"),
    ("\u201cDon\u2019t\u201d", "'\u201cDon\u2019\u2019t\u201d'"),
]


@pytest.mark.parametrize(("word", "written"), BOTH + POWERSHELL)
def test_a_command_to_copy_on_windows(word: str, written: str) -> None:
    assert windows_programs.command_line(["musicctl", word]) == f"musicctl {written}"


@pytest.mark.skipif(sys.platform != "win32", reason="needs cmd and PowerShell")
@pytest.mark.parametrize("shell", ["cmd", "powershell"])
def test_the_shells_of_windows_read_what_was_meant(shell: str, tmp_path: Path) -> None:
    words = [word for word, _written in (BOTH if shell == "cmd" else BOTH + POWERSHELL)]
    script = tmp_path / "say.py"
    script.write_text("import json, sys; print(json.dumps(sys.argv[1:]))", encoding="utf-8")
    line = windows_programs.command_line(["python", str(script), *words])
    if shell == "cmd":
        command: Any = f'cmd /d /s /c "{line}"'
    else:
        command = [
            str(Path(os.environ["SYSTEMROOT"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")),
            "-NoProfile",
            "-EncodedCommand",
            base64.b64encode(line.encode("utf-16-le")).decode(),
        ]
    env = os.environ | {"PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"}
    done = subprocess.run(
        command, env=env, capture_output=True, encoding="utf-8", errors="replace", check=False
    )
    assert json.loads(done.stdout) == words, done.stderr


def test_a_write_that_fails_leaves_nothing_behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "secrets.toml"
    path.write_text("old")

    def fail(source: object, target: object) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(writing, "replace", fail)
    with pytest.raises(PermissionError):
        writing.atomic_write_text(path, "hunter2", 0o600)
    assert [it.read_text() for it in tmp_path.iterdir()] == ["old"]


@on_linux("Windows asks the system for it")
@pytest.mark.parametrize(
    ("written", "folder"),
    [
        ("$HOME/Musik", "Musik"),
        ("$HOME/", "Music"),
        ("$HOME", "Music"),
        (r"$HOME/My \"best\" songs", 'My "best" songs'),
        ("/mnt/music", "/mnt/music"),
        ("", "Music"),
    ],
)
def test_the_music_folder_of_the_desktop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, written: str, folder: str
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "user-dirs.dirs").write_text(f'XDG_DESKTOP_DIR="$HOME/x"\nXDG_MUSIC_DIR="{written}"\n')
    assert folders.music() == Path.home() / folder


@on_linux("the monitor is busctl")
def test_a_monitor_that_ends_leaves_no_thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from musicctl.platform.posix import media

    program = tmp_path / "busctl"
    program.write_text("#!/bin/sh\n")
    program.chmod(0o755)
    monkeypatch.setattr(media, "BUSCTL", [str(program)])
    monkeypatch.setattr(media, "ENDED_AFTER", 0.01)

    class Stopped(threading.Event):
        rounds = 0

        def wait(self, timeout: float | None = None) -> bool:
            if timeout == 2.0:
                self.rounds += 1
                return self.rounds == 8 and (self.set() or True)
            return super().wait(timeout)

    before = threading.active_count()
    stopped = Stopped()
    watcher = threading.Thread(target=media.monitor, args=(lambda: None, stopped), daemon=True)
    most = 0
    real = media.log.warning

    def warn(*args: object) -> None:
        nonlocal most
        time.sleep(0.1)
        most = max(most, threading.active_count() - before)
        real(*args)

    monkeypatch.setattr(media.log, "warning", warn)
    watcher.start()
    watcher.join(60)
    assert stopped.rounds == 8 and most <= 2

"""Locks behind the text, replacing an open file, links, tasks, and ending a program with its children."""

import ctypes
import msvcrt
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

folder = Path(tempfile.mkdtemp())


def attempt(name, work):
    try:
        print(name, "->", work())
    except OSError as exc:
        print(name, "-> OSError", exc.errno, getattr(exc, "winerror", None), exc)


lock = folder / "sync.lock"
holder = lock.open("a+")
holder.write("1234")
holder.flush()
holder.seek(1 << 30)
msvcrt.locking(holder.fileno(), msvcrt.LK_NBLCK, 1)
attempt("text of a locked file", lock.read_text)
code = (
    "import msvcrt,sys\nf=open(sys.argv[1],'a+');f.seek(1<<30)\n"
    "try:\n msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);print('got it')\nexcept OSError as e:\n print('busy',e.errno)"
)
print("another process:", subprocess.run([sys.executable, "-c", code, lock], capture_output=True, text=True).stdout)
holder.close()
print("after closing:", subprocess.run([sys.executable, "-c", code, lock], capture_output=True, text=True).stdout)

target, new = folder / "a.json", folder / "b.json"
target.write_text("old")
new.write_text("new")
with target.open():
    attempt("replace while open", lambda: os.replace(new, target))
attempt("hard link", lambda: os.link(target, folder / "c.json"))
attempt("symbolic link", lambda: os.symlink(target, folder / "d.json"))
attempt("file called CON.mp3", lambda: (folder / "CON.mp3").write_text("x"))
attempt("name with a dot at the end", lambda: ((folder / "Mr.").mkdir(), os.listdir(folder)))
long = folder / ("x" * 120) / ("y" * 120)
attempt("path above 260", lambda: long.mkdir(parents=True))
attempt("unlink while open", lambda: [f := target.open(), target.unlink(), f.close()])
done = subprocess.run(
    ["schtasks", "/Create", "/F", "/TN", r"musicctl\try", "/SC", "ONLOGON", "/TR", "cmd /c exit"],
    capture_output=True, text=True)
print("task at login:", done.returncode, done.stdout.strip(), done.stderr.strip())
done = subprocess.run(
    ["schtasks", "/Create", "/F", "/TN", r"musicctl\daily", "/SC", "DAILY", "/ST", "00:10", "/TR", "cmd /c exit"],
    capture_output=True, text=True)
print("daily task:", done.returncode, done.stdout.strip(), done.stderr.strip())
print("admin here:", ctypes.windll.shell32.IsUserAnAdmin())

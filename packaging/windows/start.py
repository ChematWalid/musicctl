"""What PyInstaller packs as `tarab.exe`."""

import ctypes
import sys

from tarab.cli import main


def let_other_programs_use_their_own_libraries() -> None:
    """PyInstaller makes yt-dlp, mpv and others look into the folder of Tarab first: take that back."""
    ctypes.windll.kernel32.SetDllDirectoryW(None)


let_other_programs_use_their_own_libraries()
sys.exit(main())

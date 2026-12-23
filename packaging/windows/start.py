"""What PyInstaller packs as `musicctl.exe`."""

import ctypes
import sys

from musicctl.cli import main


def let_other_programs_use_their_own_libraries() -> None:
    """PyInstaller makes yt-dlp, mpv and others look into the folder of musicctl first: take that back."""
    ctypes.windll.kernel32.SetDllDirectoryW(None)


let_other_programs_use_their_own_libraries()
sys.exit(main())

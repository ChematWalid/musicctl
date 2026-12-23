"""What PyInstaller packs as `musicctl.exe`."""

import ctypes
import sys

from musicctl.cli import main

# Else yt-dlp, mpv and others would get the libraries that were packed for musicctl.
ctypes.windll.kernel32.SetDllDirectoryW(None)
sys.exit(main())

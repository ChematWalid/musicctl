"""Shows a file in the Explorer."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

from ...errors import MusicctlError

assert sys.platform == "win32"

_shell = ctypes.OleDLL("shell32")
"""An answer that says "failed" is an `OSError`."""
_items = ctypes.WinDLL("shell32")
_ole = ctypes.OleDLL("ole32")
_items.ILCreateFromPathW.restype = ctypes.c_void_p
_items.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
_items.ILFree.restype = None
_items.ILFree.argtypes = [ctypes.c_void_p]
_shell.SHOpenFolderAndSelectItems.argtypes = [
    *(ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.DWORD),
]


def reveal(file: Path) -> bool:
    """
    Open the folder of `file` in the Explorer, with the file selected.

    Returns:
        Whether it is selected.

    Raises:
        MusicctlError: The Explorer could not be asked.
    """
    item = None
    try:
        _ole.CoInitialize(None)
        try:
            item = _items.ILCreateFromPathW(str(file))
            if not item:
                raise FileNotFoundError("the Explorer does not know it")
            _shell.SHOpenFolderAndSelectItems(item, 0, None, 0)
        finally:
            _items.ILFree(item)
            _ole.CoUninitialize()
    except OSError as exc:
        raise MusicctlError(f"Cannot open the folder {file.parent}: {exc}") from exc
    return True

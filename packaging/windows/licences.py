"""Prints the licences of everything that is packed into the Windows program, which must come with it."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from importlib.metadata import distributions
from pathlib import Path

NAMES = ("LICENSE", "LICENCE", "COPYING", "NOTICE")
CRATES = Path.home() / ".cargo/registry/src"
FONTS = Path("gui/assets/fonts/OFL.txt")
THEMES = Path("musicctl/themes/ready/LICENCES.md")


def of_python() -> Iterator[tuple[str, Path]]:
    yield "Python", Path(sys.base_prefix, "LICENSE.txt")
    for package in distributions():
        for file in package.files or ():
            if file.name.upper().startswith(NAMES):
                yield f"{package.name} {package.version}", Path(str(file.locate()))


def of_the_window() -> Iterator[tuple[str, Path]]:
    for file in sorted(CRATES.glob("*/*/*")):
        if file.is_file() and file.name.upper().startswith(NAMES):
            yield file.parent.name, file
    yield "Fonts", FONTS
    yield "Themes", THEMES


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    found = [*of_python(), *of_the_window()]
    names = " ".join(name for name, _ in found)
    missing = [name for name in ("mutagen", "winrt", "cpui-") if name not in names]
    if missing:
        sys.exit(f"No licence found for: {', '.join(missing)}")
    for name, file in found:
        print(f"\n===== {name}: {file.name} =====\n\n{file.read_text(encoding='utf-8', errors='replace')}")


main()

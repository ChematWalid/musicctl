"""
What a change belongs to, and so what has to be tried: `python3 .github/related.py COMMIT`.

It compares COMMIT with the one that is checked out, and prints the outputs for `ci.yml`: `python` and `gui` (`true` or
`false`), and `readers`, the tests in Python that read what changed, for when not all of them run. What `AREAS` does not
know starts everything, and so does a COMMIT that is missing or not there any more.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).parent.parent


class Area(NamedTuple):
    """`paths` are the files that belong to it. A test whose source has `named` in it reads some of them."""

    paths: str
    named: str


AREAS = {
    "documents": Area(r".*\.md", r"\.md\b"),
    "gui": Area(
        r"gui/src/.*|gui/.*(?<!\.md)|tarab/actions\.py|tests/golden/(playlists|setting_search|sorting)\.json",
        r"(?<![\w-])gui[\"/]",
    ),
    "python": Area(r"(tarab|musicctl|tests)/.*(?<!\.md)", r"\b(tarab|musicctl)\b"),
}
"""A file can belong to more than one: the tests of the GUI have some files of musicctl in them."""


def areas_of(path: str) -> set[str]:
    """All of them for a file that none of them knows."""
    return {name for name, area in AREAS.items() if re.fullmatch(area.paths, path)} or set(AREAS)


def areas(changed: list[str]) -> set[str]:
    """All of them if it is not known what changed."""
    return set().union(*map(areas_of, changed)) or set(AREAS)


def readers(found: set[str], root: Path = ROOT) -> list[str]:
    """The files with tests that read something of these areas."""
    named = re.compile("|".join(AREAS[name].named for name in sorted(found)))
    files = sorted((root / "tests").rglob("test_*.py"))
    return [it.relative_to(root).as_posix() for it in files if named.search(it.read_text(encoding="utf-8"))]


def outputs(found: set[str]) -> dict[str, str]:
    """What `ci.yml` asks for."""
    alone = [] if "python" in found else readers(found)
    return {
        "python": str("python" in found).lower(),
        "gui": str("gui" in found).lower(),
        "readers": " ".join(alone),
    }


def changed_since(commit: str) -> list[str]:
    """A file that was moved counts at both places."""
    command = [
        "git",
        "-c",
        "core.quotePath=false",
        "diff",
        "--name-only",
        "--no-renames",
        commit,
        "HEAD",
        "--",
    ]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    if done.returncode:
        print(f"Everything runs, because git cannot compare: {done.stderr.strip()}", file=sys.stderr)
    return done.stdout.splitlines()


if __name__ == "__main__":
    print(
        *(f"{name}={value}" for name, value in outputs(areas(changed_since(sys.argv[1]))).items()), sep="\n"
    )

"""A made-up `uv tool install`: it notes how it was called, and its next version has one command more."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
OF_A_CLONE = (
    """while IFS='"' read -r _ version _; do echo "musicctl $version"; done < '{}/musicctl/__init__.py'"""
)
"""It says what the code of the clone says, and like the real uv it notes where links lead to."""


def version_of(itself: str, editable: bool) -> str:
    """That of a wheel by its name, or of a clone by its code."""
    if editable:
        code = Path(itself, "musicctl/__init__.py").read_text(encoding="utf-8")
        return code.split('"')[-2]
    found = re.search(r"musicctl-([0-9.]+)-py3", itself)
    return found[1] if found else ""


def main(words: list[str]) -> None:
    """Make the environment where the environment variables of uv say."""
    (HERE / "uv.json").write_text(json.dumps(words), encoding="utf-8")
    if (HERE / "uv-fails").exists():
        sys.exit("No solution found")
    editable, version = words[-2] == "--editable", version_of(words[-1], words[-2] == "--editable")
    made, links = Path(os.environ["UV_TOOL_DIR"], "musicctl"), Path(os.environ["UV_TOOL_BIN_DIR"])
    (made / "bin").mkdir(parents=True)
    links.mkdir()
    scripts = []
    for name in ("musicctl", "musicctl-more"):
        program = made / "bin" / name
        does = OF_A_CLONE.format(os.path.realpath(words[-1])) if editable else f"echo musicctl {version}"
        program.write_text(f"#!/bin/sh\n# {made}/bin/python\n{does}\n", encoding="utf-8")
        program.chmod(0o755)
        (links / name).symlink_to(program)
        scripts.append(f'{{ name = "{name}", install-path = "{links / name}" }}')
    source = f'editable = "{words[-1]}"' if editable else 'path = "/new.whl"'
    receipt = (
        f'[tool]\nrequirements = [{{ name = "musicctl", {source} }}]\nentrypoints = [{", ".join(scripts)}]\n'
    )
    (made / "uv-receipt.toml").write_text(receipt, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])

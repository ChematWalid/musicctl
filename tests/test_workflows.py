"""What builds a release cannot be exchanged by others: it is named by its contents, not by a tag that can be moved."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
WORKFLOWS = {
    path.name: path.read_text(encoding="utf-8") for path in (ROOT / ".github/workflows").glob("*.yml")
}
PACKAGE = (ROOT / "gui/package.sh").read_text(encoding="utf-8")


def test_each_action_is_a_commit_with_its_version_beside_it() -> None:
    """Dependabot changes both together."""
    used = [(name, it) for name, text in WORKFLOWS.items() for it in re.findall(r"\buses: *(.+)", text)]
    others = [(name, it) for name, it in used if not it.startswith("./")]
    pinned = re.compile(r"[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+")
    assert len(others) > 20
    assert [found for found in others if not pinned.fullmatch(found[1])] == []


def test_each_image_is_a_digest() -> None:
    images = [it for text in WORKFLOWS.values() for it in re.findall(r"docker run .*?(\w+:\S+) /src/", text)]
    assert images
    assert [it for it in images if not re.fullmatch(r"\w+:[\w.-]+@sha256:[0-9a-f]{64}", it)] == []


def test_nothing_is_run_as_it_comes_from_the_network() -> None:
    texts = {**WORKFLOWS, "package.sh": PACKAGE}
    assert [name for name, text in texts.items() if re.search(r"\|\s*(ba|z)?sh\b", text)] == []
    assert "sha256sum --check" in PACKAGE

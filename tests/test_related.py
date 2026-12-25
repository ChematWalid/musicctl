"""What GitHub leaves out after a change is not related to it, and what it shares out is all there."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REAL_PATH

ROOT = Path(__file__).parent.parent
CI = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
WINDOWS = (ROOT / ".github/workflows/windows.yml").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location("related", ROOT / ".github/related.py")
assert spec and spec.loader
related = importlib.util.module_from_spec(spec)
spec.loader.exec_module(related)

EVERYTHING = {"documents", "gui", "python"}


@pytest.mark.parametrize(
    ("changed", "found"),
    [
        (["docs/GUIDE.md", "gui/README.md"], {"documents"}),
        (["gui/src/main.rs", "gui/Cargo.lock"], {"gui"}),
        (["gui/src/app/tests/notes.md"], {"documents", "gui"}),
        (["musicctl/cli.py", "tests/conftest.py"], {"python"}),
        (["README.md", "gui/src/main.rs"], {"documents", "gui"}),
        (["musicctl/actions.py"], {"gui", "python"}),
        (["pyproject.toml"], EVERYTHING),
        (["uv.lock"], EVERYTHING),
        ([".github/workflows/ci.yml"], EVERYTHING),
        ([".github/related.py"], EVERYTHING),
        (["packaging/windows/build.ps1"], EVERYTHING),
        (["README.md", "something/new"], EVERYTHING),
        ([], EVERYTHING),
    ],
)
def test_what_a_change_belongs_to(changed: list[str], found: set[str]) -> None:
    assert related.areas(changed) == found


@pytest.mark.parametrize("commit", ["", "0" * 40])
def test_everything_runs_if_nobody_knows_what_changed(commit: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """There is no commit before a new branch, and none at all in a run that somebody starts."""
    monkeypatch.setenv("PATH", REAL_PATH)
    assert related.areas(related.changed_since(commit)) == EVERYTHING


def test_a_new_test_of_a_document_runs_by_itself(tmp_path: Path) -> None:
    new = tmp_path / "tests/of_something/test_new.py"
    new.parent.mkdir(parents=True)
    new.write_text('read(ROOT / "docs" / "GUIDE.md")\n', encoding="utf-8")
    assert related.readers({"documents"}, tmp_path) == ["tests/of_something/test_new.py"]
    assert related.readers({"gui"}, tmp_path) == []


def test_not_all_tests_read_the_documents_or_the_gui() -> None:
    found = related.outputs({"documents", "gui"})
    assert found["python"] == "false" and found["gui"] == "true"
    assert {"tests/test_docs_cover_commands.py", "tests/test_architecture.py"} <= set(
        found["readers"].split()
    )
    assert len(found["readers"].split()) < len(list((ROOT / "tests").rglob("test_*.py"))) / 3


def test_what_the_gui_takes_from_elsewhere_belongs_to_it() -> None:
    """Otherwise a change of it would not start the tests of the GUI."""
    taken = {
        (file.parent / name).resolve().relative_to(ROOT.resolve()).as_posix()
        for file in (ROOT / "gui/src").rglob("*.rs")
        for name in re.findall(r"include_(?:str|bytes)!\(\"(.+?)\"\)", file.read_text(encoding="utf-8"))
    }
    assert any(not path.startswith("gui/") for path in taken)
    assert {path for path in taken if "gui" not in related.areas_of(path)} == set()


@pytest.mark.parametrize(
    "changed",
    [
        "musicctl/updates/installing.py",
        "musicctl/platform/windows/release.py",
        "gui/src/state/updates/calls.rs",
        "gui/install.sh",
        "gui/click-through/update.json",
        "packaging/releases.py",
        "packaging/windows/old-version.pas",
        ".github/workflows/windows-installer.yml",
    ],
)
def test_what_an_update_is_made_of_starts_the_trials_of_one(changed: str) -> None:
    """They are in the jobs `gui-on-linux` and `windows`."""
    found = related.outputs(related.areas([changed]))
    for job in ("gui-on-linux", "windows"):
        condition = re.search(rf"^  {job}:\n    needs: related\n    if: (.+)$", CI, re.MULTILINE)
        assert condition
        asked = re.findall(r"outputs\.(\w+) == 'true'", condition[1])
        assert any(found[name] == "true" for name in asked)


def test_each_area_that_ci_asks_for_is_one() -> None:
    asked = set(re.findall(r"needs\.related\.outputs\.(\w+)", CI))
    assert asked == related.outputs(EVERYTHING).keys()


def collected(*options: str) -> list[str]:
    command = [sys.executable, "-m", "pytest", "-p", "tests.parts", "--collect-only", "-q", *options]
    done = subprocess.run(
        [*command, "tests/phone"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return [line for line in done.stdout.splitlines() if "::" in line]


def test_the_parts_on_windows_are_all_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the tests of one folder: which part has a test depends on the names only."""
    monkeypatch.setenv("PATH", REAL_PATH)
    [parts] = [json.loads(it) for it in re.findall(r"^ +part: (\[.+\])$", WINDOWS, re.MULTILINE)]
    assert re.search(r"pytest -q -p tests\.parts --part \$\{\{ matrix\.part \}\}$", WINDOWS, re.MULTILINE)
    found = [name for part in parts for name in collected("--part", part)]
    assert len(parts) > 1 and sorted(found) == sorted(collected())

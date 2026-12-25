"""A command loads its own module and what that needs, not all of musicctl. Counted, since a clock tells the load."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest

from musicctl.commands import COMMANDS
from musicctl.commands.built_in import ALSO_SOURCES, BUILT_IN
from musicctl.commands.first_word import asked_for
from musicctl.core.config import MusicConfig
from musicctl.query.stages import STAGES

HEAVY = {"mutagen", "sqlite3", "http.client", "musicctl.download", "musicctl.history", "musicctl.sinks"}
PROGRAM = """
import json, sys
from musicctl.cli import main
sys.argv[0] = "musicctl"
try:
    main()
except SystemExit:
    pass
print(json.dumps(sorted(sys.modules)))
"""


def loaded(cfg: MusicConfig, *words: str) -> set[str]:
    """The modules after a run of a new process."""
    run = subprocess.run(
        [sys.executable, "-c", PROGRAM, *words, "-c", str(cfg.path)],
        cwd=Path(__file__).parent.parent,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return set(json.loads(run.stdout.splitlines()[-1]))


@pytest.mark.parametrize(
    ("words", "module", "most"),
    [
        (("--version",), "", 90),
        (("list", "--names"), "list_cmd", 110),
        (("list",), "list_cmd", 110),
        (("theme", "list", "--names"), "theme", 110),
        (("smart", "list"), "smart", 110),
    ],
    ids=["version", "names", "list", "themes", "smart"],
)
def test_only_what_is_needed_is_loaded(
    cfg: MusicConfig, words: tuple[str, ...], module: str, most: int
) -> None:
    found = loaded(cfg, *words)
    assert found & HEAVY == set()
    commands = {
        name.removeprefix("musicctl.commands.") for name in found if name.startswith("musicctl.commands.")
    }
    assert commands & set(BUILT_IN) == set(filter(None, [module]))
    ours = {name for name in found if name.split(".")[0] == "musicctl"}
    assert len(ours) <= most, sorted(ours)


def _imported(file: Path) -> set[str]:
    """The modules of Python that a file loads at once, as far as this system has them."""
    tree = ast.parse(file.read_text("utf-8")).body
    names = {name.name for it in tree if isinstance(it, ast.Import) for name in it.names}
    names |= {str(it.module) for it in tree if isinstance(it, ast.ImportFrom) and not it.level}
    return {name for name in names if find_spec(name.partition(".")[0])} - {"ctypes.wintypes"}


@pytest.mark.parametrize("system", ["posix", "windows"])
def test_what_each_system_adds_is_light_too(cfg: MusicConfig, system: str) -> None:
    ours = {name.rpartition(".")[2] for name in loaded(cfg, "list") if name.startswith("musicctl.platform.")}
    folder = Path(__file__).parent.parent / "musicctl/platform" / system
    names = set().union(*(_imported(file) for file in folder.glob("*.py") if file.stem in ours))
    program = f"import json, sys, {', '.join(sorted(names))}; print(json.dumps(sorted(sys.modules)))"
    run = subprocess.run([sys.executable, "-c", program], capture_output=True, encoding="utf-8", check=True)
    assert set(json.loads(run.stdout)) & HEAVY == set()


def test_the_table_has_each_command_with_its_module() -> None:
    found: dict[str, set[str]] = {module: set() for module in BUILT_IN}
    for name, spec in COMMANDS.items():
        found[spec.run.__module__.rpartition(".")[2]].add(name)
    assert found == {module: set(names) for module, names in BUILT_IN.items()}
    folder = Path(__file__).parent.parent / "musicctl/commands"
    registering = {path.stem for path in folder.glob("*.py") if "register(" in path.read_text("utf-8")}
    assert registering - {"base", "__init__"} == set(BUILT_IN)


def test_the_commands_that_are_sources_too() -> None:
    assert {
        name for name in COMMANDS.names() if name in STAGES.names() and STAGES.get(name).takes_clauses
    } == (ALSO_SOURCES)


@pytest.mark.parametrize(
    ("line", "found"),
    [
        ("--version", []),
        ("-n -c x.toml -V", []),
        ("--config=x.toml list Mix", ["list"]),
        ("--lock-timeout 1 add x", ["add"]),
        ("ls", None),
        ("-h list", None),
        ("nonsense", None),
        ("--explain list", None),
        ("", None),
    ],
)
def test_what_is_asked_for(line: str, found: list[str] | None) -> None:
    assert asked_for(line.split()) == found

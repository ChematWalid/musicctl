"""What says `musicctl` for the package goes on working: plugins, packages with entry points, and timers of older versions."""

from __future__ import annotations

import importlib
import subprocess
import sys
import tomllib
from importlib.metadata import EntryPoint, EntryPoints
from pathlib import Path

import pytest

import musicctl
import tarab
from tarab import registry
from tarab.registry import Registry
from tarab.sinks import SINKS

ROOT = Path(__file__).parent.parent
MODULES = sorted(
    ".".join(path.relative_to(Path(tarab.__file__).parent).with_suffix("").parts)
    for path in Path(tarab.__file__).parent.glob("*/*.py")
    if path.parent.name not in ("platform", "helpers") and not path.stem.startswith("_")
)


def test_a_module_has_two_names_and_is_there_once() -> None:
    from musicctl.core.config import MusicConfig as Former
    from musicctl.sinks import SINKS as FORMER_SINKS

    from tarab.core.config import MusicConfig

    assert Former is MusicConfig and FORMER_SINKS is SINKS
    assert musicctl.__version__ == tarab.__version__


@pytest.mark.parametrize("name", MODULES)
def test_every_module_is_found_by_the_former_name(name: str) -> None:
    if name == "lyrics.live":
        pytest.importorskip("curses", reason="Python has no curses on Windows", exc_type=ImportError)
    present = importlib.import_module(f"tarab.{name}")
    assert importlib.import_module(f"musicctl.{name}") is present
    assert (
        present.__name__ == f"tarab.{name}" and present.__spec__ and present.__spec__.name == present.__name__
    )


def test_a_module_that_is_nowhere_is_an_ordinary_error() -> None:
    with pytest.raises(ModuleNotFoundError, match=r"tarab\.nothing"):
        importlib.import_module("musicctl.nothing")


def test_folders_that_a_clone_still_has_are_not_taken_for_the_package(tmp_path: Path) -> None:
    """Git leaves the caches of the former modules, and Python takes any folder for a package."""
    package = tmp_path / "musicctl"
    for left in ("commands", "core"):
        (package / left / "__pycache__").mkdir(parents=True)
    source = Path(musicctl.__file__).read_text(encoding="utf-8")
    (package / "__init__.py").write_text(source, encoding="utf-8")
    code = "import musicctl.core.config as it; print(it.__file__)"
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import sys; sys.path[:0] = [{str(tmp_path)!r}, {str(Path.cwd())!r}]; {code}",
        ],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    assert Path(done.stdout.strip()) == Path(tarab.__file__).parent / "core/config.py"


def test_the_former_module_runs_the_command() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "musicctl", "--version"], capture_output=True, encoding="utf-8", check=True
    )
    assert done.stdout.strip().endswith(f" {tarab.__version__}")


def test_the_command_of_a_clone_starts_before_the_clone_goes_forward() -> None:
    """The updater of 0.4.2 tries the new environment on its old code first, which has no `tarab` yet."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["scripts"]["musicctl"] == "musicctl.cli:main"


def test_packages_with_entry_points_of_either_name_are_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    points = [EntryPoint(name, "json:loads", f"{name}.things") for name in ("tarab", "musicctl", "another")]
    loaded: list[str] = []
    monkeypatch.setattr("importlib.metadata.entry_points", lambda: EntryPoints(points))
    monkeypatch.setattr(EntryPoint, "load", lambda self: loaded.append(self.name))
    Registry[int]("thing", f"{registry.PRESENT}.things").load_plugins()
    assert loaded == ["tarab", "musicctl"]

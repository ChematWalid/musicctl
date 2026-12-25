"""The fonts that the GUI can have: which are offered, and what holds when one is gone."""

from __future__ import annotations

import json
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.platform.fonts import font_files
from musicctl.themes import font_file, fonts
from musicctl.themes.font_file import SCRIPTS, families

type Run = Callable[..., Any]

LATIN, ARABIC, JAPANESE = SCRIPTS["Latin"], SCRIPTS["Arabic"], SCRIPTS["Japanese"]
ARCHIVO = Path(__file__).parent.parent / "gui/assets/fonts/Text.ttf"


def short_form(letters: str) -> bytes:
    """Form 4 of the table of letters, with one part for each."""
    codes = [*sorted(map(ord, letters)), 0xFFFF]
    count = len(codes)
    deltas = [(1 - code) & 0xFFFF for code in codes[:-1]] + [1]
    rows = [*codes, 0, *codes, *deltas, *[0] * count]
    return struct.pack(f">7H{len(rows)}H", 4, 16 + 8 * count, 0, 2 * count, 0, 0, 0, *rows)


def long_form(letters: str) -> bytes:
    codes = sorted(map(ord, letters))
    rows = [number for code in codes for number in (code, code, 1)]
    return struct.pack(f">HHIII{len(rows)}I", 12, 0, 16 + 4 * len(rows), 0, len(codes), *rows)


def made_up(
    name: str, letters: str, form: Callable[[str], bytes] = short_form, kind: int = 0, unicode: bool = True
) -> bytes:
    """A font file with only what musicctl looks at."""
    text = name.encode("utf-16-be")
    tables = {
        b"OS/2": bytes(30) + bytes([kind, 0]),
        b"cmap": struct.pack(">4HI", 0, 1, 3, 1 if unicode else 0, 12) + form(letters),
        b"name": struct.pack(">9H", 0, 1, 18, 3, 1, 0x409, 1, len(text), 0) + text,
    }
    at, rows, body = 12 + 16 * len(tables), b"", b""
    for tag, table in tables.items():
        rows += tag + struct.pack(">3I", 0, at + len(body), len(table))
        body += table
    return b"\0\1\0\0" + struct.pack(">4H", len(tables), 0, 0, 0) + rows + body


@pytest.fixture
def there(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with all fonts that this computer has."""
    folder = tmp_path / "fonts"
    folder.mkdir()
    for name, letters in (("Plain", LATIN), ("arabesque", LATIN + ARABIC), ("Nihon", LATIN + JAPANESE)):
        (folder / f"{name}.ttf").write_bytes(made_up(name, letters))
    monkeypatch.setattr(fonts, "font_files", lambda: sorted(folder.iterdir()))
    return folder


@pytest.fixture
def run(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command that must end with `code`, and returns its data, or what is said about the error."""

    def _run(*args: str, code: int = 0) -> Any:
        capsys.readouterr()
        assert main(["-c", str(cfg.path), "--json", *args]) == code
        envelope = json.loads(capsys.readouterr().out)
        return envelope["error"]["message"] if code else envelope["data"]

    return _run


def offered(run: Run, key: str = "gui.font") -> dict[str, dict[str, Any]]:
    [setting] = [it for it in run("config", "options")["settings"] if it["key"] == key]
    return {choice["value"]: choice for choice in setting["choices"]}


def test_a_real_font_is_read() -> None:
    [found] = families(ARCHIVO)
    assert found.name and found.scripts == {"Latin"}


@pytest.mark.parametrize("form", [short_form, long_form])
def test_the_letters_of_a_font_are_known(tmp_path: Path, form: Callable[[str], bytes]) -> None:
    file = tmp_path / "a.ttf"
    for letters, scripts in ((LATIN, {"Latin"}), (LATIN + ARABIC, {"Latin", "Arabic"}), (LATIN[1:], set())):
        file.write_bytes(made_up("A", letters, form))
        assert {script for it in families(file) for script in it.scripts} == scripts


def test_each_family_of_a_collection_is_read(tmp_path: Path) -> None:
    file, start = tmp_path / "both.ttc", 20
    first, second = made_up("One", LATIN), made_up("Two", LATIN)

    def moved(font: bytes, by: int) -> bytes:
        rows = [struct.unpack_from(">4s3I", font, 12 + 16 * i) for i in range(3)]
        head = b"".join(struct.pack(">4s3I", tag, 0, at + by, size) for tag, _, at, size in rows)
        return font[:12] + head + font[60:]

    head = b"ttcf" + struct.pack(">4I", 0x10000, 2, start, start + len(first))
    file.write_bytes(head + moved(first, start) + moved(second, start + len(first)))
    assert [it.name for it in families(file)] == ["One", "Two"]


def test_only_fonts_that_can_write_are_offered(there: Path, run: Run) -> None:
    (there / "signs.ttf").write_bytes(made_up("Signs", LATIN, kind=font_file.SIGNS))
    (there / "dingbats.ttf").write_bytes(made_up("Dingbats", LATIN, unicode=False))
    (there / "arabic.ttf").write_bytes(made_up("Only Arabic", ARABIC))
    (there / "damaged.ttf").write_bytes(made_up("Damaged", LATIN)[:90])
    (there / "empty.otf").write_bytes(b"")
    (there / "old.pcf").write_bytes(made_up("Old", LATIN))
    found = offered(run)
    assert list(found) == ["", "arabesque", "Nihon", "Plain"]
    assert offered(run, "gui.title_font").keys() == found.keys()
    assert found["Plain"]["about"] == "Arabic and Japanese letters come from the usual fonts."
    assert found["arabesque"]["about"] == "Japanese letters come from the usual fonts."


def test_a_font_is_set_by_its_name_and_only_if_it_is_there(there: Path, run: Run) -> None:
    run("config", "set", "gui.font", "PLAIN")
    run("config", "set", "gui.title_font", "Nihon")
    worn = run("theme", "list")["fonts"]
    assert (worn["font"], worn["title_font"], worn["problems"]) == ("Plain", "Nihon", {})
    assert "gui.font must be one of" in run("config", "set", "gui.font", "Gone", code=2)
    run("config", "set", "gui.font", "")
    assert run("theme", "list")["fonts"]["font"] == ""


def test_a_font_that_is_gone_is_said_and_the_usual_one_steps_in(there: Path, run: Run) -> None:
    run("config", "set", "gui.font", "Plain")
    (there / "Plain.ttf").unlink()
    worn = run("theme", "list")["fonts"]
    assert worn["font"] == "" and "“Plain” is not installed" in worn["problems"]["font"]
    choice = offered(run)["Plain"]
    assert not choice["usable"] and choice["why"] == "not installed"


def test_the_usual_look_brings_the_usual_fonts_back(there: Path, run: Run) -> None:
    run("config", "set", "gui.font", "Plain")
    run("config", "set", "gui.title_font", "Nihon")
    run("theme", "use", "Paper")
    assert run("theme", "list")["fonts"]["font"] == "Plain", "a theme leaves the font as it is"
    run("theme", "use", "musicctl", "--usual-fonts")
    worn = run("theme", "list")["fonts"]
    assert (worn["font"], worn["title_font"]) == ("", "")
    run("undo", "--theme")
    worn = run("theme", "list")["fonts"]
    assert (worn["font"], worn["title_font"]) == ("Plain", "Nihon")


def test_the_gui_can_tell_whether_the_settings_are_others_now(
    there: Path, run: Run, cfg: MusicConfig
) -> None:
    before = run("theme", "list")["fonts"]
    assert cfg.path and before["settings"] == str(cfg.path.resolve())
    assert before["stamp"] == str(cfg.path.stat().st_mtime_ns)
    run("config", "set", "gui.font", "Plain")
    assert run("theme", "list")["fonts"]["stamp"] != before["stamp"]


def test_this_computer_is_asked() -> None:
    assert all(file.is_file() for file in font_files())
    assert all("Latin" in it.scripts for it in fonts.installed())

"""Theme files, what is hard to read in them, and `musicctl theme`."""

from __future__ import annotations

import colorsys
import json
import os
import random
import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.themes import fields, readable, store
from musicctl.themes.fields import BY_KEY, FIELDS, Values
from musicctl.themes.file import MAX_BYTES, parse
from musicctl.themes.store import PRESENT, folder, ready

type Run = Callable[..., Any]

DARK = "#0b0c0d"


@pytest.fixture
def run(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command that must end with `code`, and returns its data, or what is said about the error."""

    def _run(*args: str, code: int = 0) -> Any:
        capsys.readouterr()
        assert main(["-c", str(cfg.path), "--json", *args]) == code
        envelope = json.loads(capsys.readouterr().out)
        return envelope["error"]["message"] if code else envelope["data"]

    return _run


@pytest.fixture
def place(cfg: MusicConfig) -> Path:
    path = folder(cfg)
    path.mkdir(exist_ok=True)
    return path


def theme(run: Run, name: str) -> dict[str, Any]:
    [found] = [it for it in run("theme", "list")["themes"] if it["name"] == name]
    return dict(found)


def another(field: fields.Field, now: object) -> object:
    """A value that `field` can have, and has not."""
    if field.kind in ("colour", "accent"):
        return DARK
    if field.kind == "number":
        return field.min if now != field.min else field.max
    return next(value for value, _ in field.choices if value != now)


def as_file(values: Values) -> str:
    return "\n".join(f"{key} = {json.dumps(value)}" for key, value in values.items())


def test_the_present_look_says_every_field_and_the_others_have_a_reason() -> None:
    assert ready()[0].name == PRESENT and ready()[0].said.values.keys() == BY_KEY.keys()
    for it in ready():
        assert it.said.name == it.name and it.said.about and not it.said.unknown, it.name
    assert len({it.said.about for it in ready()}) == len(ready()) > 3


@pytest.mark.parametrize("key", BY_KEY)
def test_a_file_written_by_hand_changes_each_field(run: Run, place: Path, key: str) -> None:
    now = ready()[0].values
    wanted = another(BY_KEY[key], now[key])
    (place / "Mine.toml").write_text(as_file({key: wanted}), encoding="utf-8")
    found = theme(run, "Mine")
    assert found["values"] == {**now, key: wanted} and not found["problem"]
    run("theme", "use", "mine")
    look = run("theme", "list")["look"]
    assert (look["theme"], look["values"][key], look["problem"]) == ("Mine", wanted, "")


@pytest.mark.parametrize("key", BY_KEY)
def test_a_wrong_field_is_named_and_the_present_look_is_on(run: Run, place: Path, key: str) -> None:
    (place / "Mine.toml").write_text("", encoding="utf-8")
    run("theme", "use", "Mine")
    for wrong in ("true", '"#12"', "99999", "[1]", "nan"):
        (place / "Mine.toml").write_text(f"{key} = {wrong}", encoding="utf-8")
        look = run("theme", "list")["look"]
        assert look["theme"] == PRESENT and look["values"] == ready()[0].values
        assert f"'Mine' cannot be used: {key} must be" in look["problem"], wrong
        assert key in run("theme", "use", "Mine", code=1)
        field = BY_KEY[key]
        assert field.kind != "number" or f"from {field.min} to {field.max}" in look["problem"]


@pytest.mark.parametrize(
    "data", [b"\xff\xfe\x00", b"a = ", b"[" * 60_000, b"light = 3", b"x" * MAX_BYTES * 2]
)
def test_a_damaged_file_never_stops_the_list(run: Run, place: Path, data: bytes) -> None:
    (place / "Bad.toml").write_bytes(data)
    assert theme(run, "Bad")["problem"]
    run("config", "set", "gui.theme", "Bad")
    assert run("theme", "list")["look"]["theme"] == PRESENT
    if len(data) < MAX_BYTES:
        run("theme", "delete", "Bad")
        assert not (place / "Bad.toml").exists()


def test_a_theme_that_is_gone_and_wrong_settings_are_said(run: Run, cfg: MusicConfig) -> None:
    assert cfg.path
    with cfg.path.open("a", encoding="utf-8") as file:
        file.write('\n[gui]\ntheme = "Gone"\nbrightness = "dim"\naccent = "reddish"\n')
    look = run("theme", "list")["look"]
    assert (look["theme"], look["brightness"], look["accent"]) == (PRESENT, "desktop", "theme")
    assert all(word in look["problem"] for word in ("'Gone'", "gui.brightness", "gui.accent"))


def test_what_a_newer_version_wrote_is_kept_with_the_comments(run: Run, place: Path) -> None:
    text = '# mine\nglow = 3\ncorners = 2 # small\n\n[dark]\ntext = "#ffffff"\nshine = "#aaaaaa"\n'
    (place / "New.toml").write_text(text, encoding="utf-8")
    assert theme(run, "New")["unknown"] == ["glow", "dark.shine"]
    run(
        "theme", "save", "New", "--set", "corners=5", "--set", "dark.text=#eee", "--set", "light.text=#111111"
    )
    new = (place / "New.toml").read_text(encoding="utf-8")
    assert "# mine\nglow = 3\ncorners = 5 # small" in new and 'shine = "#aaaaaa"' in new
    assert parse(new.encode()).values == {"corners": 5, "dark.text": "#eeeeee", "light.text": "#111111"}


def test_a_copy_says_only_what_is_another(run: Run, place: Path) -> None:
    run("theme", "save", "Night", "--from", "Black", "--set", "corners=0", "--set", "row_height=32")
    said = tomllib.loads((place / "Night.toml").read_text(encoding="utf-8"))
    assert said["copied_from"] == "Black" and said["corners"] == 0 and "row_height" not in said
    assert said["dark"]["background"] == "#000000" and "light" not in said


def test_themes_of_musicctl_stay_and_names_are_free(run: Run) -> None:
    for args in (("save", "Black", "--set", "corners=0"), ("rename", "Black", "Mine"), ("delete", "Black")):
        assert "belongs to musicctl" in run("theme", *args, code=2)
    run("theme", "save", "Night", "--from", "Black")
    for args in (("save", "night", "--from", "Black"), ("save", "PAPER", "--from", "Black")):
        assert "already" in run("theme", *args, code=2)
    assert "already" in run("theme", "rename", "Night", "paper", code=2)
    assert "did you mean 'Night'" in run("theme", "use", "Nigt", code=2)


def test_a_name_that_no_file_can_have_is_changed_and_told(run: Run, place: Path) -> None:
    checked = run("theme", "check", "Black", "--name", "AC/DC: night?")
    assert (checked["name"], checked["free"]) == ("AC_DC_ night_", True)
    assert run("theme", "save", "AC/DC: night?", "--from", "Black")["theme"] == "AC_DC_ night_"
    assert not run("theme", "check", "Black", "--name", "AC/DC: night?")["free"]
    assert run("theme", "rename", "AC_DC_ night_", "../../up")["theme"] == "_.._up"
    assert [path.name for path in place.iterdir()] == ["_.._up.toml"]


def test_a_theme_that_was_changed_meanwhile_is_not_overwritten(run: Run, place: Path) -> None:
    run("theme", "save", "Night", "--from", "Black")
    stamp = theme(run, "Night")["stamp"]
    run("theme", "save", "Night", "--set", "corners=1", "--was", stamp)
    assert "changed by something else" in run(
        "theme", "save", "Night", "--set", "corners=9", "--was", stamp, code=2
    )
    assert theme(run, "Night")["values"]["corners"] == 1


def test_undo_takes_each_change_back_and_does_it_again(run: Run, place: Path) -> None:
    def state() -> tuple[str, dict[str, str]]:
        files = {path.name: path.read_text(encoding="utf-8") for path in place.iterdir()}
        return run("theme", "list")["look"]["theme"], files

    run("theme", "save", "Night", "--from", "Black")
    for args in (
        ("use", "Night"),
        ("save", "Night", "--set", "corners=1"),
        ("rename", "Night", "Evening"),
        ("rename", "Evening", "EVENING"),
        ("delete", "Evening"),
        ("use", "Paper"),
        ("save", "Other", "--from", "Paper", "--use"),
    ):
        before = state()
        run("theme", *args)
        after = state()
        assert after != before
        run("undo", "--theme")
        assert state() == before, args
        run("undo", "--theme")
        assert state() == after, args


def test_a_theme_that_is_on_stays_on_under_its_new_name_and_goes_when_deleted(run: Run) -> None:
    run("theme", "save", "Night", "--from", "Black")
    run("theme", "use", "Night")
    run("theme", "rename", "Night", "Evening")
    assert run("theme", "list")["look"]["theme"] == "Evening"
    run("theme", "delete", "Evening")
    look = run("theme", "list")["look"]
    assert (look["theme"], look["problem"]) == (PRESENT, "")


def test_a_dry_run_writes_nothing(run: Run, cfg: MusicConfig, place: Path) -> None:
    assert cfg.path
    before = cfg.path.read_bytes()
    run("-n", "theme", "save", "Night", "--from", "Black")
    run("-n", "theme", "use", "Black")
    assert not list(place.iterdir()) and cfg.path.read_bytes() == before


def test_nothing_was_changed_yet(run: Run) -> None:
    assert "No theme was changed yet" in run("undo", "--theme", code=2)
    assert "--theme goes with neither" in run("undo", "--theme", "--list", code=2)


@pytest.mark.parametrize("name", [it.name for it in ready()])
def test_a_theme_looks_the_same_on_another_computer(
    run: Run, cfg: MusicConfig, tmp_path: Path, name: str
) -> None:
    run("theme", "export", name, "-o", str(tmp_path / "shared.toml"))
    data = (tmp_path / "shared.toml").read_bytes()
    (tmp_path / "shared.toml").write_bytes(b"\xef\xbb\xbf" + data.replace(b"\n", b"\r\n"))
    assert "already" in run("theme", "import", str(tmp_path / "shared.toml"), code=2)
    assert run("theme", "import", str(tmp_path / "shared.toml"), "--name", "Theirs")["theme"] == "Theirs"
    assert theme(run, "Theirs")["values"] == theme(run, name)["values"]
    assert run("theme", "list")["look"]["theme"] == PRESENT, "it is not on"


def files_in(path: Path) -> set[Path]:
    return {it for it in path.rglob("*") if it.is_file()}


@pytest.mark.parametrize(
    "name", ["../up", "..\\up", "/etc/passwd", "C:\\x", "CON", "a\u0000b", ".", "x" * 5000, "\u202egnp"]
)
def test_the_name_in_a_file_never_says_where_it_goes(
    run: Run, place: Path, tmp_path: Path, name: str
) -> None:
    file = tmp_path / "from-a-stranger.toml"
    file.write_text(f"name = {json.dumps(name)}\ncorners = 1", encoding="utf-8")
    before = files_in(tmp_path)
    saved = run("theme", "import", str(file))["theme"]
    new = {path for path in files_in(tmp_path) - before if path.suffix == ".toml"}
    assert new == {place / f"{saved}.toml"}
    assert len(saved.encode()) < 200 and saved.isprintable() and not re.search(r'[<>:"/\\|?*]', saved)


@pytest.mark.parametrize(
    "data",
    [
        b"x" * (MAX_BYTES + 1),
        b"\xff\xfe\x00c",
        b"[" * 50_000,
        b"corners = " + b"9" * 20_000,
        b"corners = [[1]]",
        b"[corners]\nx = 1",
        b"[dark]\ntext = 5",
        b'[dark]\ntext = "url(http://a.example/x)"',
        b'[[dark]]\ntext = "#ffffff"',
        "\n".join(f"a{i} = 1" for i in range(500)).encode(),
    ],
    ids=["large", "not UTF-8", "deep", "huge number", "list", "table", "number", "address", "tables", "many"],
)
def test_hostile_files_are_refused_in_words(run: Run, place: Path, tmp_path: Path, data: bytes) -> None:
    file = tmp_path / "bad.toml"
    file.write_bytes(data)
    assert "bad.toml is no theme: " in run("theme", "import", str(file), code=2)
    assert not list(place.iterdir())


def test_links_and_folders_are_no_files_to_import(run: Run, place: Path, tmp_path: Path) -> None:
    (tmp_path / "real.toml").write_text("corners = 1", encoding="utf-8")
    try:
        (tmp_path / "link.toml").symlink_to(tmp_path / "real.toml")
    except OSError:
        pytest.skip("links need a right on Windows")
    if hasattr(os, "mkfifo"):
        os.mkfifo(tmp_path / "pipe.toml")
        assert "cannot be read" in run("theme", "import", str(tmp_path / "pipe.toml"), code=1)
    for name in ("link.toml", "gone.toml", "."):
        assert "cannot be read" in run("theme", "import", str(tmp_path / name), code=1)
    assert not list(place.iterdir())


def test_what_is_not_known_is_named_and_left_out(run: Run, place: Path, tmp_path: Path) -> None:
    text = (
        'font = "/etc/x.ttf"\nrun = "rm"\ncorners = 3\n[dark]\npicture = "http://a.example"\n[more]\nx = 1\n'
    )
    (tmp_path / "Theirs.toml").write_text(text, encoding="utf-8")
    done = run("theme", "import", str(tmp_path / "Theirs.toml"))
    assert done["left_out"] == ["font", "run", "dark.picture", "more"]
    assert tomllib.loads((place / "Theirs.toml").read_text(encoding="utf-8")) == {
        "name": "Theirs",
        "format": 1,
        "corners": 3,
    }


def test_a_backup_brings_the_themes_back(run: Run, place: Path, tmp_path: Path) -> None:
    run("theme", "save", "Night", "--from", "Black", "--set", "corners=1")
    run("theme", "use", "Night")
    values = theme(run, "Night")["values"]
    run("backup", "-o", str(tmp_path / "b.zip"))
    run("theme", "delete", "Night")
    assert run("restore", str(tmp_path / "b.zip"))["themes"] == ["Night"]
    look = run("theme", "list")["look"]
    assert (look["theme"], look["values"]) == ("Night", values)


@pytest.mark.parametrize("name", [it.name for it in ready()])
def test_the_ready_made_themes_can_be_read(name: str) -> None:
    [it] = [it for it in ready() if it.name == name]
    assert readable.unreadable(it.values) == [] and readable.corrected(it.values) == {}


def test_high_contrast_has_seven_to_one() -> None:
    [it] = [it for it in ready() if it.name == "High contrast"]
    for side in fields.SIDES:
        backs = [it.values[f"{side}.{name}"] for name in readable.GROUNDS]
        for text in ("text", "quiet_text", "accent", "error"):
            least = min(readable.contrast(it.values[f"{side}.{text}"], back) for back in backs)
            assert least >= 7, (side, text, least)


def random_values(rng: random.Random) -> Values:
    def one(field: fields.Field) -> object:
        if field.kind == "accent" and rng.random() < 0.4:
            return fields.COVER
        if field.kind in ("colour", "accent"):
            return f"#{rng.randrange(1 << 24):06x}"
        return rng.randint(field.min, field.max) if field.kind == "number" else rng.choice(field.choices)[0]

    return {key: one(field) for field in FIELDS for key in field.keys}


def hue(colour: str) -> tuple[float, float]:
    """The hue, and how much there is of it."""
    red, green, blue = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    found = colorsys.rgb_to_hls(red, green, blue)[0]
    return found, max(red, green, blue) - min(red, green, blue)


def test_any_theme_can_be_read_after_the_button() -> None:
    rng = random.Random(452)
    for _ in range(150):
        values = random_values(rng)
        changes = readable.corrected(values)
        assert readable.unreadable({**values, **changes}) == [], values
        for key, colour in changes.items():
            (before, much), (after, left) = hue(values[key]), hue(colour)
            away = abs(before - after)
            assert min(much, left) < 0.2 or min(away, 1 - away) < 0.03, (key, values[key], colour)


def test_only_what_is_hard_to_read_changes_and_as_little_as_needed() -> None:
    present = ready()[0].values
    changes = readable.corrected({**present, "dark.quiet_text": "#606060"})
    assert changes.keys() == {"dark.quiet_text"}
    backs = [present[f"dark.{name}"] for name in readable.PLAIN]
    assert all(readable.contrast(changes["dark.quiet_text"], back) >= readable.FOR_TEXT for back in backs)
    assert readable.contrast(changes["dark.quiet_text"], "#353535") < 6


def test_a_theme_in_one_colour_is_allowed_said_and_corrected(run: Run) -> None:
    grey = [f"--set={key}=#777777" for key, field in BY_KEY.items() if field.kind in ("colour", "accent")]
    run("theme", "save", "Grey", "--from", PRESENT, *grey)
    run("theme", "use", "Grey")
    found = theme(run, "Grey")
    assert "Quiet text on the sidebar and the player bar" in [pair["words"] for pair in found["unreadable"]]
    run("theme", "save", "Grey", "--readable")
    after = theme(run, "Grey")
    assert not after["unreadable"] and after["values"] == {**found["values"], **found["corrected"]}


def test_options_that_do_not_belong_together_are_refused(run: Run) -> None:
    for args in (("use",), ("list", "Black"), ("use", "Black", "--set", "corners=1"), ("rename", "Black")):
        assert run("theme", *args, code=2)
    assert "did you mean 'corners'" in run("theme", "check", "Black", "--set", "corner=1", code=2)
    assert "from 0 to 16" in run("theme", "check", "Black", "--set", "corners=17", code=2)


def test_the_accent_of_the_settings_is_a_colour(run: Run) -> None:
    for text, kept in (("#1A7F5A", "#1a7f5a"), ("123456", "#123456"), ("cover", "cover"), ("theme", "theme")):
        run("config", "set", "gui.accent", text)
        assert run("theme", "list")["look"]["accent"] == kept
    assert "must be a colour" in run("config", "set", "gui.accent", "blue-ish", code=2)


def test_names_are_completed(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["-c", str(cfg.path), "theme", "list", "--names"]) == 0
    assert capsys.readouterr().out.splitlines() == [it.name for it in store.ready()]


def test_the_guide_has_every_field_and_theme() -> None:
    guide = (Path(__file__).parent.parent / "docs" / "GUIDE.md").read_text(encoding="utf-8")
    rows = {found[1]: found[0] for found in re.finditer(r"^\| `(\w+)` \|.*$", guide, flags=re.M)}
    for field in FIELDS:
        limits = [value for value, _ in field.choices] or [str(field.min), str(field.max)] * (field.max > 0)
        assert field.label in rows[field.name] and all(it in rows[field.name] for it in limits), field.name
    assert [it.name for it in ready() if f"**{it.name}**: {it.said.about}" not in guide] == []


def test_the_gui_is_built_with_the_themes_that_there_are(run: Run) -> None:
    """After a change: `musicctl --json theme list` in an empty home, its `data` with an empty `folder`."""
    file = Path(__file__).parent.parent / "gui" / "assets" / "themes.json"
    assert json.loads(file.read_text(encoding="utf-8")) == {**run("theme", "list"), "folder": ""}

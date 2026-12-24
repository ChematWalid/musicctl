"""Programs that musicctl installs itself. The package managers are stand-ins."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.services import installing, setup
from tests.conftest import REAL_PATH, executable, on_linux

pytestmark = on_linux("the stand-ins are shell scripts; the installer in CI uses the real winget")


@pytest.fixture
def computer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder with the only programs of a computer: winget, which can install all of them."""
    folder = tmp_path / "programs"
    folder.mkdir()
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    managers = {"winget": "winget install --id {}", "uv": "uv tool install {}"}
    monkeypatch.setattr(setup, "INSTALLERS", managers)
    monkeypatch.setattr(installing, "UNATTENDED", {"winget": ("--silent",), "uv": ()})
    packages = {
        "shinchiro.mpv": "mpv",
        "yt-dlp.yt-dlp": "yt-dlp",
        "Gyan.FFmpeg": "ffmpeg ffprobe",
        "astral-sh.uv": "",
    }
    cases = "\n".join(f"{package}) new='{names}';;" for package, names in packages.items())
    program(
        folder, "winget", f'echo "$@" >> {folder}/asked\ncase $3 in\n{cases}\nesac\n{puts(folder, "$new")}'
    )
    (folder / "uv-to-come").write_text(f"#!/bin/sh\nPATH={REAL_PATH}\n{puts(folder, '$3')}")
    (folder / "uv-to-come").chmod(0o755)
    return folder


def program(folder: Path, name: str, text: str) -> None:
    (folder / name).write_text(f"#!/bin/sh\nPATH={REAL_PATH}\n{text}\n")
    executable(folder / name)


def puts(folder: Path, names: str) -> str:
    """What makes the programs `names`; the package of uv is one that is ready."""
    make = f"printf '#!/bin/sh\\n' > {folder}/$name; chmod +x {folder}/$name"
    return (
        f"for name in {names}; do {make}; done\n"
        f'[ "$3" != astral-sh.uv ] || mv {folder}/uv-to-come {folder}/uv\n'
    )


def ask(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, list[str]]:
    code = main(["-c", str(cfg.path), "setup", *args])
    return code, capsys.readouterr().out.splitlines()


def states(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    """What the installer reads: three fields in each line."""
    _, lines = ask(cfg, capsys, "--programs")
    return {name: state for name, state, _ in (line.split("\t") for line in lines)}


def test_all_that_is_missing_is_installed_and_found_at_once(
    computer: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    before = states(cfg, capsys)
    assert before == {"mpv": "needed", "yt-dlp": "needed", "spotdl": "needed", "ffmpeg": "needed"}
    code, lines = ask(cfg, capsys, "--install", *before)
    assert (code, lines) == (0, [f"{name}: installed." for name in before])
    assert set(states(cfg, capsys).values()) == {"installed"}
    assert (computer / "asked").read_text().splitlines()[0] == "install --id shinchiro.mpv --silent"
    asked = (computer / "asked").read_text()
    ask(cfg, capsys, "--install", *before)
    assert (computer / "asked").read_text() == asked, "what is there is not installed again"


def test_the_line_of_a_program_says_what_it_is_for_and_what_comes_with_it(computer: Path) -> None:
    line = next(it.text for it in installing.offers() if it.name == "spotdl")
    assert line.startswith("spotdl, for Spotify, playlists and the login of YouTube Music")
    assert line.endswith("It brings uv, which it needs.")


def test_the_guide_still_opens_after_the_installer(
    computer: Path, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The installer runs before the first start, and leaves an activity log."""
    assert main(["setup", "--install", *setup.PROGRAMS]) == 0
    capsys.readouterr()
    assert main(["--json", "setup"]) == 0
    found = json.loads(capsys.readouterr().out)["data"]
    assert found["needed"]
    assert all(it["found"] for it in found["programs"])


def test_one_that_fails_says_why_and_the_others_come(
    computer: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """winget draws a bar with \\r, and says the reason in the last line."""
    bar = r"printf '  -\r  \\\r ██▒▒  50%%\r\n"
    fails = f"case $3 in *mpv) {bar}No internet.\\r\\n\\n'; exit 1;; esac"
    text = (computer / "winget").read_text().replace("case $3 in", f"{fails}\ncase $3 in", 1)
    (computer / "winget").write_text(text)
    code, lines = ask(cfg, capsys, "--install", "mpv", "yt-dlp")
    assert (code, lines) == (1, ["mpv: winget: No internet.", "yt-dlp: installed."])


def test_a_way_that_asks_for_a_password_is_only_named(
    computer: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    program(computer, "pacman", f"touch {computer}/started")
    program(computer, "sudo", f"touch {computer}/started")
    monkeypatch.setattr(setup, "INSTALLERS", {"pacman": "sudo pacman -S {}", "uv": "uv tool install {}"})
    assert set(states(cfg, capsys).values()) == {"impossible"}
    code, lines = ask(cfg, capsys, "--install", "mpv", "spotdl")
    assert code == 1 and lines[0] == "mpv: Install it in a terminal: sudo pacman -S mpv"
    assert lines[1] == "spotdl: Install it in a terminal: sudo pacman -S uv"
    assert not (computer / "started").exists()


def test_without_a_package_manager_the_page_is_named(
    computer: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (computer / "winget").unlink()
    code, lines = ask(cfg, capsys, "--install", "mpv")
    assert (code, lines) == (1, ["mpv: It cannot be installed from here. See https://mpv.io/installation/"])


def test_a_dry_run_installs_nothing(
    computer: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["-c", str(cfg.path), "--dry-run", "setup", "--install", "mpv"]) == 0
    assert capsys.readouterr().out.startswith("mpv\tneeded\t")
    assert not (computer / "asked").exists()


def test_another_name_is_refused(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        main(["-c", str(cfg.path), "setup", "--install", "calc"])
    assert refused.value.code == 2

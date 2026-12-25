"""Programs that musicctl installs itself. The package managers are stand-ins."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from musicctl.cli import main
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig
from musicctl.core.models import TrackResult
from musicctl.core.store import PlaylistStore
from musicctl.download import YouTubeRefusesError
from musicctl.download.spotdl_env import find_spotdl
from musicctl.platform.windows import programs as windows
from musicctl.services import fetching, installing, setup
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
    unattended = {"winget": ("--silent",), "uv": ()}
    monkeypatch.setattr(installing, "UNATTENDED", unattended)
    monkeypatch.setattr(setup, "UNATTENDED", unattended)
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
    assert line.startswith("spotDL, for Spotify, playlists and the login of YouTube Music")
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


@pytest.fixture
def without_winget(computer: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Only what each Windows has is there: PowerShell and curl."""
    (computer / "winget").unlink()
    monkeypatch.setattr(setup, "INSTALLERS", {name: windows.INSTALLERS[name] for name in LEFT})
    archive = computer / "made.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        for name in setup.PROGRAMS:
            zipped.writestr(f"build/bin/{name}.exe", "#!/bin/sh\n")
        zipped.writestr("build/bin/ffprobe.exe", "#!/bin/sh\n")
        zipped.writestr("../outside", "")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    downloads = {name: (f"https://example.org/{name}.zip", digest) for name in windows.DOWNLOADS}
    monkeypatch.setattr(fetching, "DOWNLOADS", downloads)
    monkeypatch.setattr(fetching, "DOWNLOADED", str(computer / "got"))
    for module in (installing, setup):
        monkeypatch.setattr(module, "UNATTENDED", windows.UNATTENDED)
    program(
        computer,
        "powershell",
        f'printf "%s\\n" "$@" > {computer}/told\nmv {computer}/uv-to-come {computer}/uv',
    )
    program(computer, "curl", f"while [ $# -gt 2 ]; do shift; done\ncp {archive} $1")
    return computer


LEFT = ("winget", "uv", "powershell", "musicctl")


def test_without_winget_everything_can_be_ticked(without_winget: Path) -> None:
    offers = installing.offers()
    assert {it.state for it in offers} == {"needed"}
    assert {it.name: it.brings for it in offers} == {"mpv": "", "yt-dlp": "uv", "spotdl": "uv", "ffmpeg": ""}
    assert all(it["installs"] for it in setup.programs())


def test_without_winget_uv_comes_from_its_makers(
    without_winget: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    code, lines = ask(cfg, capsys, "--install", "yt-dlp", "spotdl")
    assert (code, lines) == (0, ["yt-dlp: installed.", "spotdl: installed."])
    *_, command, script, trap = (without_winget / "told").read_text().splitlines()
    assert command == "-Command" and trap.startswith("; trap {")
    assert script == "irm https://astral.sh/uv/install.ps1 | iex"


def test_a_download_is_unpacked_into_a_folder_of_its_own(without_winget: Path) -> None:
    got = without_winget / "got" / "ffmpeg"
    assert fetching.fetch("ffmpeg") == ""
    assert {"ffmpeg.exe", "ffprobe.exe"} <= {it.name for it in got.iterdir()}
    assert not [it for it in got.iterdir() if it.suffix == ".part" or it.name == "outside"]
    assert not (without_winget / "outside").exists()


def test_another_file_than_expected_is_not_installed(
    without_winget: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fetching, "DOWNLOADS", {"mpv": ("https://example.org/mpv.zip", "0" * 64)})
    assert "is damaged, or not the file that was released" in fetching.fetch("mpv")
    assert not list((without_winget / "got" / "mpv").iterdir())


def test_without_internet_the_reason_is_named(
    without_winget: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    program(without_winget, "curl", "echo 'curl: (6) Could not resolve host: github.com' >&2; exit 6")
    program(without_winget, "powershell", "echo There is no internet.; exit 1")
    code, lines = ask(cfg, capsys, "--install", "mpv", "spotdl")
    needs = f"It needs uv, which could not be installed. powershell: There is no internet. See {setup.TOOL_PAGES['uv']}"
    assert (code, lines) == (1, ["mpv: curl: (6) Could not resolve host: github.com", f"spotdl: {needs}"])


def test_what_is_downloaded_is_found_afterwards() -> None:
    assert windows.DOWNLOADS.keys() == {
        name for name, it in setup.PROGRAMS.items() if setup.ITSELF in it.packages
    }


def test_every_tool_that_may_be_missing_has_a_page() -> None:
    assert setup.TOOL_PAGES.keys() == setup.TOOLS.keys()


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


class Terminal(io.StringIO):
    """Somebody who types this."""

    def isatty(self) -> bool:
        return True


@pytest.fixture
def at_terminal(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    def types(text: str) -> None:
        monkeypatch.setattr("sys.stdin", Terminal(text))
        monkeypatch.setattr("sys.stderr", Terminal())

    return types


NEEDS_IT = [
    ("auth", "spotify", "--start"),
    ("auth", "ytmusic", "--start"),
    ("sync", "spotify"),
    ("add", "https://open.spotify.com/track/1", "-p", "Mix"),
    ("recommend", "--from-history"),
    ("recommend", "--daily"),
    ("setup", "--find-artist", "Mira"),
]


@pytest.mark.parametrize("args", NEEDS_IT, ids=" ".join)
def test_whatever_needs_spotdl_says_so_in_the_same_way(
    computer: Path, cfg: MusicConfig, args: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    """That is what lets the GUI ask. A program that reads JSON is not asked, and nothing is installed."""
    assert main(["-c", str(cfg.path), "setup", "--genres", "Jazz"]) == 0
    assert main(["-c", str(cfg.path), "playlist", "create", "Mix"]) == 0
    capsys.readouterr()
    assert main(["-c", str(cfg.path), "--json", *args]) == 1
    answer = json.loads(capsys.readouterr().out)
    assert answer["meta"]["needs"] == "spotdl"
    assert answer["error"]["action"] == "install_programs"
    assert not (computer / "asked").exists()


def test_in_a_terminal_it_is_installed_and_the_command_goes_on(
    computer: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str], at_terminal: Callable[[str], None]
) -> None:
    at_terminal("y\n")
    assert main(["-c", str(cfg.path), "auth", "ytmusic", "--start"]) == 0
    assert "music.youtube.com" in capsys.readouterr().out
    assert "It brings uv, which it needs." in cast(Terminal, sys.stderr).getvalue()
    assert (computer / "asked").read_text() == "install --id astral-sh.uv --silent\n"


def test_no_leaves_everything_as_it_was(
    computer: Path, cfg: MusicConfig, at_terminal: Callable[[str], None]
) -> None:
    at_terminal("\n")
    assert main(["-c", str(cfg.path), "auth", "ytmusic", "--start"]) == 1
    assert not (computer / "asked").exists()


def test_a_failure_names_the_reason_and_the_commands(
    computer: Path, cfg: MusicConfig, at_terminal: Callable[[str], None]
) -> None:
    program(computer, "winget", "echo No internet.; exit 1")
    at_terminal("y\n")
    assert main(["-c", str(cfg.path), "auth", "ytmusic", "--start"]) == 1
    said = cast(Terminal, sys.stderr).getvalue()
    assert "winget: No internet." in said
    assert "By hand: winget install --id astral-sh.uv, then uv tool install spotdl" in said


def test_a_timer_is_never_asked(
    computer: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("nobody is there"))
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main(["-c", str(cfg.path), "sync", "spotify"]) == 1
    assert not (computer / "asked").exists()


def test_the_end_of_the_input_is_a_no(
    computer: Path, cfg: MusicConfig, at_terminal: Callable[[str], None]
) -> None:
    at_terminal("")
    assert main(["-c", str(cfg.path), "auth", "ytmusic", "--start"]) == 1
    assert not (computer / "asked").exists()


@pytest.mark.parametrize("where", ["builtins.input", "musicctl.services.installing.install"])
def test_ctrl_c_cancels_the_command(
    computer: Path,
    cfg: MusicConfig,
    at_terminal: Callable[[str], None],
    monkeypatch: pytest.MonkeyPatch,
    where: str,
) -> None:
    def interrupted(*_: object) -> None:
        raise KeyboardInterrupt

    at_terminal("y\n")
    monkeypatch.setattr(where, interrupted)
    assert main(["-c", str(cfg.path), "auth", "ytmusic", "--start"]) == 130
    assert "Interrupted." in cast(Terminal, sys.stderr).getvalue()


LINK = "https://open.spotify.com/track/1"


@pytest.fixture
def two_songs(monkeypatch: pytest.MonkeyPatch, cfg: MusicConfig) -> list[str]:
    """One is found by its name, the other is a link to Spotify. Returns what was downloaded."""
    downloaded: list[str] = []

    def download(_: MusicConfig, query: str = "", title: str = "", **__: object) -> TrackResult:
        if query:
            find_spotdl()
        name = "Linked" if query else title
        downloaded.append(name)
        path = cfg.tracks_dir / f"Mira - {name}.mp3"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        return TrackResult(path=path, label=f"Mira - {name}", duration=60, reused=False)

    monkeypatch.setattr("musicctl.ops.batch.resolve_and_download", download)
    monkeypatch.setattr("musicctl.ops.importing.resolve_and_download", download)
    return downloaded


def lists(folder: Path) -> dict[str, Path]:
    rows = [{"artist": "Mira", "title": "Bahr"}, {"url": LINK}]
    (folder / "songs.json").write_text(json.dumps(rows))
    (folder / "Mix.m3u").write_text(
        f"#EXTM3U\n#EXTINF:60,Mira - Bahr\nBahr.mp3\n#EXTINF:60,Mira - Linked\n{LINK}\n"
    )
    return {"batch": folder / "songs.json", "import": folder / "Mix.m3u"}


@pytest.mark.parametrize("command", ["batch", "import"])
def test_a_list_goes_on_and_has_nothing_twice(
    computer: Path,
    cfg: MusicConfig,
    tmp_path: Path,
    two_songs: list[str],
    at_terminal: Callable[[str], None],
    command: str,
) -> None:
    at_terminal("y\n")
    line = ["-c", str(cfg.path), command, str(lists(tmp_path)[command]), "-p", "Mix"]
    assert main(line) == 0
    assert "Linked" in two_songs
    names = [entry.filename for entry in PlaylistStore(cfg).load("Mix")]
    assert sorted(names) == ["Mira - Bahr.mp3", "Mira - Linked.mp3"]


@pytest.mark.parametrize("command", ["batch", "import"])
def test_a_list_that_may_have_songs_twice_is_not_run_again(
    computer: Path,
    cfg: MusicConfig,
    tmp_path: Path,
    two_songs: list[str],
    at_terminal: Callable[[str], None],
    command: str,
) -> None:
    at_terminal("y\n")
    line = ["-c", str(cfg.path), command, str(lists(tmp_path)[command]), "-p", "Mix", "--force"]
    assert main(line) == 1
    assert not (computer / "asked").exists()
    assert len(PlaylistStore(cfg).load("Mix")) == 1


def test_a_list_says_what_youtube_refused_and_which_program_it_needs(
    computer: Path,
    cfg: MusicConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def download(_: MusicConfig, query: str = "", **__: object) -> TrackResult:
        if query:
            find_spotdl()
        raise YouTubeRefusesError

    monkeypatch.setattr("musicctl.ops.batch.resolve_and_download", download)
    assert main(["-c", str(cfg.path), "--json", "batch", str(lists(tmp_path)["batch"]), "-p", "Mix"]) == 1
    answer = json.loads(capsys.readouterr().out)
    assert [row["title"] for row in answer["data"]["left"]] == ["Bahr"]
    assert [row["row"] for row in answer["data"]["failed"]] == [2]
    assert answer["meta"]["needs"] == "spotdl"


def test_a_program_of_several_steps_is_not_run_again(
    computer: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    def needs(text: str) -> str:
        assert main(["-c", str(cfg.path), "--json", "query", text]) == 2
        return str(json.loads(capsys.readouterr().out)["meta"]["needs"])

    assert needs("library | play --background") == "mpv"
    assert needs("library | add Mix; library | play --background") == ""


def test_the_activity_has_one_run_that_went_well(
    computer: Path, cfg: MusicConfig, tmp_path: Path, two_songs: list[str], at_terminal: Callable[[str], None]
) -> None:
    at_terminal("y\n")
    assert main(["-c", str(cfg.path), "batch", str(lists(tmp_path)["batch"]), "-p", "Mix"]) == 0
    [entry] = ActivityLog(cfg.state_dir).entries()
    assert (entry.state, entry.error, entry.action, entry.missing) == ("done", None, "", 0)


def test_ffmpeg_without_its_ffprobe_is_offered(
    computer: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    program(computer, "ffmpeg", "")
    assert states(cfg, capsys)["ffmpeg"] == "needed"


@pytest.mark.parametrize("command", ["batch", "import"])
def test_a_missing_program_in_the_middle_keeps_the_songs_before_and_after(
    computer: Path, cfg: MusicConfig, tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    names = ["Alpha - One", "Mira Vale - Bahr", "Beta - Two"]
    rows = tmp_path / ("songs.json" if command == "batch" else "songs.m3u")
    m3u = "\n".join(["#EXTM3U", *(f"#EXTINF:60,{name}\n{name}.mp3" for name in names)])
    rows.write_text(json.dumps([{"query": name} for name in names]) if command == "batch" else m3u)
    assert main(["-c", str(cfg.path), "--json", command, str(rows), "-p", "Mix"]) == 1
    assert json.loads(capsys.readouterr().out)["meta"]["needs"]
    kept = [entry.filename for entry in PlaylistStore(cfg).load("Mix")]
    assert kept == ["Alpha - One.mp3", "Beta - Two.mp3"]

"""`tarab import` / `tarab export` end to end on the sandbox library (no network)."""

from __future__ import annotations

import json
import sys
from pathlib import Path, PureWindowsPath
from urllib.parse import quote

import pytest

from tarab.cli import main
from tarab.core.fsutil import on_another_computer
from tarab.download import resolver
from tarab.ops import importing


def run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


def stored(sandbox: Path, name: str) -> list[str]:
    lines = (sandbox / "Playlists" / f"{name}.m3u8").read_text().splitlines()
    return [Path(line).name for line in lines if line and not line.startswith("#")]


def test_import_m3u_from_another_library_resolves_every_way(sandbox: Path, tmp_path: Path) -> None:
    """
    The rows: a full path in the library; a name that is in Tracks/; one found by artist and title; a file
    outside, which is copied; and one that nothing finds.
    """
    other = tmp_path / "phone"
    other.mkdir()
    (other / "Outside - Song.mp3").write_bytes(b"external")
    (other / "mix.m3u").write_text(
        "#EXTM3U\n"
        f"{sandbox / 'Tracks' / 'Alpha - One.mp3'}\n"
        "/old/library/Beta - Two.mp3\n"
        "#EXTINF:12,Gamma - Three\nnowhere/renamed.mp3\n"
        "Outside - Song.mp3\n"
        "#EXTINF:5,Nobody - Missing\nmissing.mp3\n",
        encoding="utf-8",
    )
    code = run(sandbox, "import", str(other / "mix.m3u"), "--no-download", "--no-refresh")
    assert code == 1
    assert stored(sandbox, "mix") == [
        "Alpha - One.mp3",
        "Beta - Two.mp3",
        "Gamma - Three.mp3",
        "Outside - Song.mp3",
    ]
    assert (sandbox / "Tracks" / "Outside - Song.mp3").read_bytes() == b"external"


def test_import_into_existing_playlist_skips_duplicates_and_replace(sandbox: Path, tmp_path: Path) -> None:
    run(sandbox, "add", str(sandbox / "Tracks" / "Alpha - One.mp3"), "-p", "Liked", "--no-refresh")
    pls = tmp_path / "x.pls"
    pls.write_text("[playlist]\nFile1=Alpha - One.mp3\nFile2=Delta - Four.mp3\nNumberOfEntries=2\n")
    assert run(sandbox, "import", str(pls), "-p", "liked", "--no-download", "--no-refresh") == 0
    assert stored(sandbox, "Liked") == ["Alpha - One.mp3", "Delta - Four.mp3"]
    assert run(sandbox, "import", str(pls), "-p", "Liked", "--replace", "--at", "1", "--no-refresh") == 0
    assert stored(sandbox, "Liked") == ["Alpha - One.mp3", "Delta - Four.mp3"]


@pytest.mark.parametrize("fmt", ["xspf", "pls", "jspf", "csv", "m3u8"])
def test_export_then_import_round_trips(sandbox: Path, tmp_path: Path, fmt: str) -> None:
    for stem in ("Gamma - Three", "Alpha - One"):
        run(
            sandbox,
            "add",
            str(sandbox / "Tracks" / f"{stem}.mp3"),
            "-p",
            "Mix",
            "--at",
            "end",
            "--no-refresh",
        )
    out = tmp_path / "exports"
    assert run(sandbox, "export", "Mix", "-f", fmt, "-o", str(out)) == 0
    exported = next(out.iterdir())
    assert run(sandbox, "import", str(exported), "-p", "Copy", "--no-download", "--no-refresh") == 0
    assert stored(sandbox, "Copy") == ["Gamma - Three.mp3", "Alpha - One.mp3"]


def test_export_paths_are_relative_to_output_unless_absolute(sandbox: Path, tmp_path: Path) -> None:
    run(sandbox, "add", str(sandbox / "Tracks" / "Alpha - One.mp3"), "-p", "Mix", "--no-refresh")
    rel = tmp_path / "out" / "mix.m3u"
    run(sandbox, "export", "Mix", "-o", str(rel))
    written = rel.read_text().splitlines()[-1]
    assert not Path(written).is_absolute()
    assert (rel.parent / written).resolve() == (sandbox / "Tracks" / "Alpha - One.mp3").resolve()
    run(sandbox, "export", "Mix", "-o", str(rel), "--absolute")
    assert rel.read_text().splitlines()[-1] == str(sandbox / "Tracks" / "Alpha - One.mp3")


def test_export_all_to_directory_and_stdout(
    sandbox: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for pl in ("A", "B"):
        run(sandbox, "add", str(sandbox / "Tracks" / "Alpha - One.mp3"), "-p", pl, "--no-refresh")
    capsys.readouterr()
    assert run(sandbox, "export", "--all", "-f", "xspf", "-o", str(tmp_path), "--json") == 0
    report = json.loads(capsys.readouterr().out)["data"]
    assert sorted(Path(e["file"]).name for e in report["exports"]) == ["A.xspf", "B.xspf"]
    assert run(sandbox, "export", "A", "-f", "jspf", "-o", "-") == 0
    assert json.loads(capsys.readouterr().out)["playlist"]["title"] == "A"


def test_audio_files_are_copied_into_the_library_and_into_a_playlist_if_one_is_named(
    sandbox: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    new = tmp_path / "New 100% # Song.mp3"
    new.write_bytes(b"new")
    clash = tmp_path / "Alpha - One.mp3"
    clash.write_bytes(b"another song of that name")
    before = (sandbox / "Tracks" / clash.name).read_bytes()
    capsys.readouterr()
    assert run(sandbox, "import", str(new), "--dry-run", "--no-refresh") == 0
    assert not (sandbox / "Tracks" / new.name).exists()
    capsys.readouterr()
    assert run(sandbox, "import", str(new), str(clash), "--no-refresh", "--json") == 1
    songs = json.loads(capsys.readouterr().out)["data"]["songs"]
    assert (songs["copied"], songs["playlist"], len(songs["unresolved"])) == (1, None, 1)
    assert (sandbox / "Tracks" / new.name).read_bytes() == b"new"
    assert (sandbox / "Tracks" / clash.name).read_bytes() == before
    assert not (sandbox / "Playlists" / f"{new.stem}.m3u8").exists()

    assert run(sandbox, "import", str(new), "-p", "Party", "--no-refresh") == 0
    assert stored(sandbox, "Party") == [new.name]
    assert run(sandbox, "import", str(tmp_path / "gone.mp3"), "--no-refresh") != 0


def names(sandbox: Path) -> set[str]:
    return {file.name for file in (sandbox / "Tracks").iterdir()}


def test_a_playlist_brings_only_songs_into_the_library(sandbox: Path, tmp_path: Path) -> None:
    """It may be from somebody else, and `Tracks/` is copied to the phone and is where downloads run."""
    before = names(sandbox)
    for name in ("id_rsa", "ffmpeg.exe"):
        (tmp_path / name).write_text("private")
    (tmp_path / "party.m3u8").write_text(f"{(tmp_path / 'id_rsa').as_posix()}\nid_rsa\nffmpeg.exe\n")
    assert run(sandbox, "import", str(tmp_path / "party.m3u8"), "--no-download", "--no-refresh") == 1
    assert names(sandbox) == before


def test_a_song_of_a_playlist_that_leads_to_something_else_stays_out(sandbox: Path, tmp_path: Path) -> None:
    before = names(sandbox)
    (tmp_path / "id_rsa").write_text("private")
    try:
        (tmp_path / "song.mp3").symlink_to(tmp_path / "id_rsa")
    except OSError:
        pytest.skip("this account may not make links")
    (tmp_path / "party.m3u8").write_text("song.mp3\n")
    assert run(sandbox, "import", str(tmp_path / "party.m3u8"), "--no-download", "--no-refresh") == 1
    assert run(sandbox, "import", str(tmp_path / "song.mp3"), "--no-refresh") == 1
    assert names(sandbox) == before


@pytest.mark.parametrize("name", ["id_rsa", "ffmpeg.exe"])
def test_a_row_of_a_batch_file_brings_only_songs_too(sandbox: Path, tmp_path: Path, name: str) -> None:
    before = names(sandbox)
    (tmp_path / name).write_text("private")
    rows = [{"query": str(tmp_path / name), "playlist": "Party"}]
    (tmp_path / "party.json").write_text(json.dumps(rows), encoding="utf-8")
    assert run(sandbox, "batch", str(tmp_path / "party.json"), "--no-refresh") == 1
    assert names(sandbox) == before


SHARE = r"\\host.invalid\share\x.mp3"


@pytest.mark.parametrize(
    ("path", "elsewhere"),
    [
        *((SHARE, True), (SHARE.replace("\\", "/"), True), (r"\\?\UNC\host.invalid\share\x.mp3", True)),
        *((r"C:\Music\x.mp3", False), (r"Music\x.mp3", False), ("/Music/x.mp3", False)),
    ],
)
def test_what_windows_would_log_in_to_another_computer_for(path: str, elsewhere: bool) -> None:
    assert on_another_computer(PureWindowsPath(path)) is elsewhere


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere such a name is one of this computer")
@pytest.mark.parametrize("line", [SHARE, SHARE.replace("\\", "/"), quote(SHARE)])
def test_a_file_from_somebody_else_logs_in_to_no_other_computer(
    sandbox: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    """Windows offers the login of the user to a computer as soon as anything asks for a file there."""
    asked: list[str] = []
    really = Path.is_file

    def is_file(path: Path) -> bool:
        if str(path).replace("\\", "/").startswith("//"):
            asked.append(str(path))
            return False
        return really(path)

    monkeypatch.setattr(Path, "is_file", is_file)
    (tmp_path / "party.m3u8").write_text(line + "\n")
    rows = [{"query": line, "playlist": "Party"}]
    (tmp_path / "party.json").write_text(json.dumps(rows), encoding="utf-8")
    assert run(sandbox, "import", str(tmp_path / "party.m3u8"), "--no-download", "--no-refresh") == 1
    assert run(sandbox, "-n", "batch", str(tmp_path / "party.json"), "--no-refresh") in (0, 1)
    assert asked == []


def test_a_file_that_the_user_names_may_be_on_another_computer(
    sandbox: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in (resolver, importing):
        monkeypatch.setattr(module, "on_another_computer", lambda path: True)
    song = tmp_path / "New.mp3"
    song.write_bytes(b"new")
    assert run(sandbox, "import", str(song), "--no-refresh") == 0
    song = song.rename(tmp_path / "Other.mp3")
    song.write_bytes(b"other")
    assert run(sandbox, "add", str(song), "-p", "Party", "--no-refresh") == 0
    assert {"New.mp3", "Other.mp3"} <= names(sandbox)

"""`musicctl import` / `musicctl export` end to end on the sandbox library (no network)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from musicctl.cli import main


def run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


def stored(sandbox: Path, name: str) -> list[str]:
    lines = (sandbox / "Playlists" / f"{name}.m3u8").read_text().splitlines()
    return [Path(line).name for line in lines if line and not line.startswith("#")]


def test_import_m3u_from_another_library_resolves_every_way(sandbox: Path, tmp_path: Path) -> None:
    other = tmp_path / "phone"
    other.mkdir()
    (other / "Outside - Song.mp3").write_bytes(b"external")
    (other / "mix.m3u").write_text(
        "#EXTM3U\n"
        f"{sandbox / 'Tracks' / 'Alpha - One.mp3'}\n"  # absolute path inside the library
        "/old/library/Beta - Two.mp3\n"  # same filename exists in Tracks/
        "#EXTINF:12,Gamma - Three\nnowhere/renamed.mp3\n"  # matched by artist + title
        "Outside - Song.mp3\n"  # local file outside the library -> copied in
        "#EXTINF:5,Nobody - Missing\nmissing.mp3\n",  # unresolved (no download)
        encoding="utf-8",
    )
    code = run(sandbox, "import", str(other / "mix.m3u"), "--no-download", "--no-refresh")
    assert code == 1  # one unresolved track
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
        run(sandbox, "add", str(sandbox / "Tracks" / f"{stem}.mp3"), "-p", "Mix", "--no-refresh")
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

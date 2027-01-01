"""`lyrics transcribe`: speech-to-text through a fake whisper-cli, and what happens to its lyrics later."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import ID3, SYLT, USLT

from tarab.cli import main
from tarab.lyrics.files import MACHINE_TAG, read, words_path
from tarab.lyrics.lrc import LyricLine, parse
from tarab.lyrics.sources import LYRIC_SOURCES, FetchedLyrics, TrackQuery
from tarab.lyrics.transcribe import clean
from tests.conftest import executable

FFMPEG = """#!{python}
import pathlib, sys
source = pathlib.Path(sys.argv[sys.argv.index("-i") + 1])
if "Delta" in source.name:
    sys.exit("[in#0 @ 0x55d2848f0a80] Error opening input: Invalid data found when processing input")
assert sys.argv[sys.argv.index("-ar") + 1] == "16000" and sys.argv[sys.argv.index("-ac") + 1] == "1"
pathlib.Path(sys.argv[-1]).write_text(source.stem)
"""
WHISPER = """#!{python}
import json, os, pathlib, sys
arg = lambda name: sys.argv[sys.argv.index(name) + 1]
track = pathlib.Path(arg("-f")).read_text()
here = pathlib.Path(__file__).parent
with (here / "calls").open("a") as log:
    log.write(json.dumps([track, arg("-l"), int(arg("-t")), getattr(os, "nice", lambda _: 19)(0), arg("-f")]) + "\\n")
if arg("-l") == "xx":
    sys.exit("error: unknown language 'xx'\\n\\nusage: whisper-cli [options]")
if (here / "during.py").exists():
    exec((here / "during.py").read_text())
texts = {{"Beta - Two": [" [Music]", " Thank you."]}}.get(track, [" Hello darkness", " \\u064a\\u0627 \\u062d\\u0628\\u064a\\u0628\\u064a"])
data = {{
    "model": {{"multilingual": ".en" not in arg("-m")}},
    "transcription": [{{"offsets": {{"from": 1500 * i, "to": 0}}, "text": t}} for i, t in enumerate(texts)],
}}
pathlib.Path(arg("-of") + ".json").write_text(json.dumps(data))
"""


@pytest.fixture
def lib(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    The sandbox with fake programs on PATH, a model, and lyric sources that find nothing.

    The file has a tag that can be read.
    """
    programs = sandbox / "bin"
    programs.mkdir()
    for name, script in (("ffmpeg", FFMPEG), ("whisper-cli", WHISPER)):
        (programs / name).write_text(script.format(python=sys.executable))
        executable(programs / name)
    monkeypatch.setenv("PATH", str(programs))
    (sandbox / "ggml-tiny.bin").touch()
    with (sandbox / "config.toml").open("a") as config:
        config.write(f'\n[lyrics]\nwhisper_model = "{sandbox.as_posix()}/ggml-tiny.bin"\n')
    for track in (sandbox / "Tracks").iterdir():
        track.write_bytes(b"")
        ID3().save(track)
    sources(monkeypatch, [])
    return sandbox


def sources(monkeypatch: pytest.MonkeyPatch, lines: list[LyricLine]) -> list[str]:
    """Make every lyric source answer with `lines`; returns the titles asked for."""
    asked: list[str] = []

    class Fake:
        name = "fake"
        provides_words = True

        def fetch(self, query: TrackQuery) -> FetchedLyrics:
            asked.append(query.title)
            return FetchedLyrics(lines=lines)

    for name in ("lrclib", "netease"):
        monkeypatch.setitem(LYRIC_SOURCES._items, name, Fake())
    return asked


def run(lib: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict[str, Any]]:
    """Exit code and JSON envelope of `tarab lyrics ARGV`."""
    capsys.readouterr()
    code = main(["-c", str(lib / "config.toml"), "lyrics", *argv, "--json"])
    envelope: dict[str, Any] = json.loads(capsys.readouterr().out)
    return code, envelope


def calls(lib: Path) -> list[list[Any]]:
    log = lib / "bin" / "calls"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def test_writes_marked_lrc_and_one_failure_does_not_stop_the_rest(
    lib: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    In Beta there is only "[Music]" and "Thank you.". The tags stay as they were. The temporary files are
    gone.
    """
    audio = (lib / "Tracks" / "Alpha - One.mp3").read_bytes()
    code, out = run(lib, capsys, "transcribe", "delta", "nope", "beta", "Alpha - One", "--language", "ar")
    assert code == 1
    assert out["data"]["written"] == ["Alpha - One.mp3"]
    assert out["data"]["no_speech"] == ["Beta - Two.mp3"]
    failed = {song: why.replace(".CMD", "") for song, why in out["data"]["failed"].items()}
    assert failed == {
        "nope": "not in the library",
        "Delta - Four.mp3": "ffmpeg failed (1): Error opening input: Invalid data found when processing input",
    }
    text = (lib / "Tracks" / "Alpha - One.lrc").read_text(encoding="utf-8")
    assert text == f"{MACHINE_TAG}\n[00:00.00]Hello darkness\n[00:01.50]يا حبيبي\n"
    assert not (lib / "Tracks" / "Beta - Two.lrc").exists()
    assert (lib / "Tracks" / "Alpha - One.mp3").read_bytes() == audio
    [_beta, [track, language, threads, niceness, wav]] = calls(lib)
    assert (track, language, niceness) == ("Alpha - One", "ar", 19) and 1 <= threads <= 4
    assert not Path(wav).parent.exists()


def test_machine_lyrics_are_visible_searchable_and_replaced_by_real_ones(
    lib: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is never embedded as if it were real. Without the file of misses, it is as if 30 days had passed."""
    config = ["-c", str(lib / "config.toml")]
    assert run(lib, capsys, "transcribe", "alpha")[0] == 0
    assert run(lib, capsys, "check")[1]["data"]["states"] == {"machine": 1, "missing": 3}
    assert main([*config, "search", "darkness"]) == 0
    assert "Alpha - One" in capsys.readouterr().out
    assert main([*config, "show", "alpha"]) == 0
    assert "speech-to-text" in capsys.readouterr().out

    path = lib / "Tracks" / "Alpha - One.mp3"
    run(lib, capsys, "fix", "--no-fetch")
    assert read(path).machine
    (lib / "state" / "lyrics_line_misses.json").unlink()
    sources(monkeypatch, [LyricLine(1000, "Real words")])
    assert run(lib, capsys, "fix")[1]["data"]["fetched"] == 4
    assert read(path).lines == [LyricLine(1000, "Real words")] and not read(path).machine
    assert main([*config, "search", "darkness"]) == 1


def test_real_lyrics_are_never_overwritten(lib: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tracks = lib / "Tracks"
    (tracks / "Alpha - One.lrc").write_text("words without timing\n")
    words_path(tracks / "Beta - Two.mp3").write_text("[00:01.00]<00:01.00>Hi\n")
    tags = ID3(tracks / "Gamma - Three.mp3")
    tags.add(USLT(encoding=3, lang="XXX", desc="", text="plain words"))
    tags.save(tracks / "Gamma - Three.mp3")
    tags = ID3(tracks / "Delta - Four.mp3")
    tags.add(SYLT(encoding=3, lang="XXX", format=2, type=1, desc="", text=[("One", 1000)]))
    tags.save(tracks / "Delta - Four.mp3")
    before = {p: p.read_bytes() for p in tracks.iterdir()}
    code, out = run(lib, capsys, "transcribe", "--force", "alpha", "beta", "gamma", "delta")
    assert code == 0 and set(out["data"]["skipped"].values()) == {"has lyrics"}
    assert len(out["data"]["skipped"]) == 4 and not calls(lib)
    assert {p: p.read_bytes() for p in tracks.iterdir()} == before


def test_lyrics_that_appear_while_transcribing_win(lib: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lrc = lib / "Tracks" / "Alpha - One.lrc"
    (lib / "bin" / "during.py").write_text(f"pathlib.Path({str(lrc)!r}).write_text('[00:01.00]Real')")
    _code, out = run(lib, capsys, "transcribe", "alpha")
    assert out["data"]["skipped"] == {"Alpha - One.mp3": "has lyrics"} and lrc.read_text() == "[00:01.00]Real"


def test_force_redoes_only_machine_lyrics(lib: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(lib, capsys, "transcribe", "alpha")
    assert "already transcribed" in str(run(lib, capsys, "transcribe", "alpha")[1]["data"]["skipped"])
    assert run(lib, capsys, "transcribe", "alpha", "--force")[1]["data"]["written"] == ["Alpha - One.mp3"]
    assert len(calls(lib)) == 2


def test_real_lyrics_are_looked_up_first(
    lib: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = sources(monkeypatch, [LyricLine(1000, "Real words")])
    _code, out = run(lib, capsys, "transcribe", "alpha")
    assert out["data"]["skipped"] == {"Alpha - One.mp3": "has lyrics"} and asked == ["One"]
    assert not calls(lib)
    run(lib, capsys, "transcribe", "beta", "--no-fetch")
    assert asked == ["One"] and len(calls(lib)) == 1


def test_dry_run_reads_stdin_and_does_nothing(
    lib: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import io

    asked = sources(monkeypatch, [])
    monkeypatch.setattr("sys.stdin", io.StringIO("   1. Alpha - One\n"))
    code, out = run(lib, capsys, "transcribe", "--dry-run")
    assert code == 0 and out["data"]["would_transcribe"] == ["Alpha - One.mp3"]
    assert not asked and not calls(lib) and not list((lib / "Tracks").glob("*.lrc"))


def test_missing_program_or_model_is_explained(
    lib: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (lib / "ggml-tiny.bin").unlink()
    code, out = run(lib, capsys, "transcribe", "alpha")
    assert code == 2 and "ggml-tiny.bin does not exist" in out["error"]["message"]
    for file in (lib / "bin").glob("whisper-cli*"):
        file.unlink()
    code, out = run(lib, capsys, "transcribe", "alpha")
    assert code == 2 and "'whisper-cli', which is not found" in out["error"]["message"]


def test_language_problems_are_reported(lib: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(lib, capsys, "transcribe", "alpha", "--language", "xx")
    assert code == 1
    said = out["data"]["failed"]["Alpha - One.mp3"].replace(".CMD", "")
    assert said == "whisper-cli failed (1): error: unknown language 'xx'"
    (lib / "ggml-tiny.bin").rename(lib / "ggml-tiny.en.bin")
    config = lib / "config.toml"
    config.write_text(config.read_text().replace("ggml-tiny.bin", "ggml-tiny.en.bin"))
    code, out = run(lib, capsys, "transcribe", "alpha", "--language", "ar")
    assert code == 1 and "only knows English" in out["data"]["failed"]["Alpha - One.mp3"]
    assert run(lib, capsys, "transcribe", "alpha", "--language", "en")[0] == 0


def test_other_actions_reject_track_names(lib: Path) -> None:
    assert main(["-c", str(lib / "config.toml"), "lyrics", "live", "alpha"]) == 2


@pytest.mark.parametrize(
    ("heard", "kept"),
    [
        (["[Music]", "♪ Hello ♪", "(upbeat music)", "*música*"], ["Hello"]),
        (["Hello", "Subtitles by the Amara.org community", "Thanks for watching!"], ["Hello"]),
        (["اشتركوا في القناة", "يا حبيبي"], ["يا حبيبي"]),
        (["[موسيقى]", "شكرا"], []),
        (["Thank you."], []),
        (["Thank you", "for loving me"], ["Thank you", "for loving me"]),
        (["(clippers buzzing)"], []),
        (["Play that music (to me)"], ["Play that music (to me)"]),
        (["Again"] * 4 + ["End"], ["Again"] * 4 + ["End"]),
        (["Start"] + ["Again."] * 20 + ["End"], ["Start", "Again.", "End"]),
        (["Again"] * 20, []),
    ],
)
def test_clean_drops_only_known_inventions(heard: list[str], kept: list[str]) -> None:
    assert [line.text for line in clean([LyricLine(i, t) for i, t in enumerate(heard)])] == kept


def test_marker_is_not_a_lyric_line() -> None:
    assert parse(f"{MACHINE_TAG}\n[00:01.00]Hi\n") == [LyricLine(1000, "Hi")]


def test_only_a_transcript_is_transcribed_again(lib: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Neither lyrics that somebody edited, nor those of several songs of which one had its lyrics removed."""
    song = lib / "Tracks" / "Alpha - One.mp3"
    again = ("transcribe", song.name, "--force", "--no-fetch")
    run(lib, capsys, "transcribe", song.name)
    song.with_suffix(".lrc").write_text(f"{MACHINE_TAG}\n[00:00.00]Old guess\n", encoding="utf-8")
    assert run(lib, capsys, "read", song.name)[1]["data"]["can_transcribe_again"] is True
    assert run(lib, capsys, *again)[1]["data"]["written"] == [song.name]
    assert read(song).lines[0].text == "Hello darkness"

    run(lib, capsys, "edit", song.name, "--lines", '[{"start": 1, "text": "Hello, darkness"}]')
    assert run(lib, capsys, "read", song.name)[1]["data"]["can_transcribe_again"] is False
    skipped = run(lib, capsys, *again)[1]["data"]["skipped"]
    assert skipped == {song.name: "its lyrics were edited by hand"}

    run(lib, capsys, "remove", song.name)
    skipped = run(lib, capsys, "transcribe", "Gamma - Three.mp3", *again[1:])[1]["data"]["skipped"]
    assert skipped == {song.name: "its lyrics were removed by hand"}
    assert run(lib, capsys, *again)[1]["data"]["written"] == [song.name]


def test_writing_down_again_can_be_taken_back(lib: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A second time it is the new transcript again. The first transcript can be taken back in the same way."""
    song = lib / "Tracks" / "Alpha - One.mp3"
    lrc, old = song.with_suffix(".lrc"), f"{MACHINE_TAG}\n[00:00.00]Old guess\n"
    undo = ["-c", str(lib / "config.toml"), "undo", "--lyrics", song.name]
    run(lib, capsys, "transcribe", song.name)
    assert run(lib, capsys, "read", song.name)[1]["data"]["can_undo"] is True
    assert main(undo) == 0 and not lrc.exists()
    lrc.write_text(old, encoding="utf-8")
    run(lib, capsys, "transcribe", song.name, "--force", "--no-fetch")
    new = lrc.read_text(encoding="utf-8")
    assert "Hello darkness" in new
    assert main(undo) == 0 and lrc.read_text(encoding="utf-8") == old
    assert main(undo) == 0 and lrc.read_text(encoding="utf-8") == new and read(song).machine

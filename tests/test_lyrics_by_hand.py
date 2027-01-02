"""Lyrics that somebody edits or removes, wherever they are from: they stay so, and it can be taken back."""

from __future__ import annotations

import io
import json
import shutil
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

import mutagen
import pytest
from mutagen.flac import FLAC
from mutagen.id3 import ID3, SYLT, TIT2, USLT

from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.lyrics import by_hand
from tarab.lyrics.embedded import embed, embedded, packed, text_frame
from tarab.lyrics.files import MACHINE_TAG, read, sidecar, words_path, write
from tarab.lyrics.fix import FixOptions, fix
from tarab.lyrics.lrc import LyricLine
from tarab.lyrics.origins import FILENAME, Origins
from tarab.lyrics.sources import LYRIC_SOURCES, FetchedLyrics, TrackQuery
from tarab.lyrics.told import Line, from_lrc
from tarab.lyrics.words import parse_enhanced
from tarab.ops.audio_duplicates import _copy_lyrics
from tarab.ops.library.adding import add
from tests.test_lyrics import mp3
from tests.test_tag_fill import every_format, needs_ffmpeg, tone

NAME = "Alpha - One.mp3"
LINES = [{"start": 1.5, "text": "Put the kettle on"}, {"start": 4, "text": "and wait"}]
FOUND = FetchedLyrics(
    lines=[LyricLine(500, "Found")], words=parse_enhanced("[00:00.50]<00:00.50>Found <00:00.90>it\n")
)

type Run = Callable[..., Any]


@pytest.fixture
def run(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command that has to work, and returns its data."""

    def command(*argv: str, code: int = 0) -> Any:
        capsys.readouterr()
        got = main(["-c", str(sandbox / "config.toml"), "--json", *argv])
        envelope = json.loads(capsys.readouterr().out)
        assert got == code, envelope
        return envelope["data"] if code == 0 else envelope["error"]["message"]

    return command


@pytest.fixture(autouse=True)
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every source finds `FOUND`; the titles that were asked for."""
    titles: list[str] = []

    class Finds:
        name = "lrclib"
        provides_words = True

        def fetch(self, query: TrackQuery) -> FetchedLyrics:
            titles.append(query.title)
            return FOUND

    for name in ("lrclib", "netease"):
        monkeypatch.setitem(LYRIC_SOURCES._items, name, Finds())
    return titles


def tagged(song: Path, *frames: USLT | SYLT) -> None:
    tags = ID3(song)
    for frame in (TIT2(encoding=3, text="One"), *frames):
        tags.add(frame)
    tags.save(song)


def flac(song: Path, lyrics: str) -> None:
    info = struct.pack(">HH", 4096, 4096) + bytes(6) + bytes([0x0A, 0xC4, 0x42, 0xF0]) + bytes(20)
    song.write_bytes(b"fLaC" + b"\x80" + len(info).to_bytes(3, "big") + info)
    tags = FLAC(song)
    tags["title"], tags["lyrics"] = "One", lyrics
    tags.save()


def from_a_source(song: Path, cfg: MusicConfig) -> None:
    fix(cfg, [song], FixOptions())


def from_whisper(song: Path, cfg: MusicConfig) -> None:
    sidecar(song).write_text(f"{MACHINE_TAG}\n[00:01.00]Heard\n", encoding="utf-8")


def from_a_file(song: Path, cfg: MusicConfig) -> None:
    sidecar(song).write_bytes("[00:01.00]caf\xe9\n".encode("latin-1"))


def from_the_tags(song: Path, cfg: MusicConfig) -> None:
    tagged(
        song, SYLT(encoding=3, lang="eng", format=2, type=1, desc="x", text=[("One", 1000), ("Two", 3050)])
    )


def without_times(song: Path, cfg: MusicConfig) -> None:
    tagged(song, USLT(encoding=3, lang="eng", desc="x", text="One\nTwo"))


ORIGINS = {
    "lrclib": from_a_source,
    "speech": from_whisper,
    "file": from_a_file,
    "file, in the tags": from_the_tags,
    "file, without times": without_times,
}


def everything(song: Path) -> tuple[object, ...]:
    """All that is saved of its lyrics."""
    files = [path.read_bytes() if path.is_file() else None for path in (sidecar(song), words_path(song))]
    frames = {key: str(frame) for key, frame in ID3(song).items()}
    return (*files, frames)


@pytest.mark.parametrize("origin", ORIGINS)
def test_lyrics_from_everywhere_are_edited_removed_and_come_back(
    cfg: MusicConfig, run: Run, origin: str, asked: list[str]
) -> None:
    song = mp3(cfg.tracks_dir, NAME)
    tagged(song)
    ORIGINS[origin](song, cfg)
    before, told = everything(song), run("lyrics", "read", NAME)
    assert told["origin"] == origin.partition(",")[0] and told["lines"] and not told["can_undo"]
    assert run("show", NAME)["lyrics_from"] == told["origin_in_words"]
    asked.clear()

    run("lyrics", "edit", NAME, "--lines", json.dumps(LINES))
    now = run("lyrics", "read", NAME)
    assert [(line["start"], line["text"]) for line in now["lines"]] == [
        (1.5, "Put the kettle on"),
        (4.0, "and wait"),
    ]
    assert (now["origin"], now["origin_in_words"], now["can_undo"]) == ("edited", "Edited by hand", True)
    assert read(song).uslt_synced and not words_path(song).exists()
    assert fix(cfg, [song], FixOptions(again=True, removed_too=True)).by_hand == [NAME] and asked == []
    run("undo", "--lyrics", NAME)
    assert everything(song) == before
    assert run("lyrics", "read", NAME)["origin"] == told["origin"]

    run("lyrics", "remove", NAME)
    assert read(song).kind == "none" and not sidecar(song).exists() and not words_path(song).exists()
    assert str(ID3(song)["TIT2"]) == "One"
    assert run("lyrics", "read", NAME)["origin"] == "removed"
    assert fix(cfg, [song], FixOptions(again=True)).by_hand == [NAME] and asked == []
    run("undo", "--lyrics", NAME)
    assert everything(song) == before
    run("undo", "--lyrics", NAME)
    assert read(song).kind == "none"


def test_the_lyrics_in_the_tags_of_another_format_follow(cfg: MusicConfig, run: Run) -> None:
    song = cfg.tracks_dir / "Beta - Two.flac"
    flac(song, "Only text")
    assert run("lyrics", "read", song.name)["lines"] == [
        {"start": None, "end": None, "text": "Only text", "words": []}
    ]
    run("lyrics", "edit", song.name, "--lines", json.dumps(LINES))
    assert FLAC(song)["lyrics"] == ["[00:01.50]Put the kettle on\n[00:04.00]and wait\n"]
    run("lyrics", "remove", song.name)
    assert "lyrics" not in FLAC(song) and FLAC(song)["title"] == ["One"]
    run("undo", "--lyrics", song.name)
    run("undo", "--lyrics", song.name)
    run("lyrics", "remove", song.name, code=2)
    assert read(song).kind == "none"


@needs_ffmpeg
@every_format
def test_every_format_keeps_its_sound_and_other_tags(cfg: MusicConfig, run: Run, ext: str) -> None:
    song = tone(cfg.tracks_dir / f"Zeta - Six.{ext}", seconds=1)
    embed(
        song,
        packed([text_frame("Old")]) if ext == "mp3" else [("\xa9lyr" if ext == "m4a" else "lyrics", "Old")],
    )
    length = mutagen.File(song).info.length
    run("lyrics", "edit", song.name, "--lines", json.dumps(LINES))
    assert "Put the kettle on" in str(mutagen.File(song).tags)
    run("lyrics", "remove", song.name)
    after = mutagen.File(song)
    assert embedded(song) == [] and "keep me" in str(after.tags) and after.info.length == length
    run("undo", "--lyrics", song.name)
    assert "Put the kettle on" in str(mutagen.File(song).tags)


def test_a_line_that_is_moved_takes_its_words_along(cfg: MusicConfig, run: Run) -> None:
    """The other line gets another text, so the times of its words go."""
    song = mp3(cfg.tracks_dir, NAME)
    words_path(song).write_text("[00:01.00]<00:01.00>I <00:01.50><3 you\n[00:03.00]<00:03.00>Bye\n")
    write(song, [LyricLine(1000, "I <3 you"), LyricLine(3000, "Bye")], cfg.playlists_dir)
    lines = run("lyrics", "read", NAME)["lines"]
    lines[0]["start"], lines[1]["text"] = 2.0, "Good bye"
    run("lyrics", "edit", NAME, "--lines", json.dumps(lines))
    first, second = run("lyrics", "read", NAME)["lines"]
    assert first["words"] == [{"start": 2.0, "text": "I "}, {"start": 2.5, "text": "<3 you"}]
    assert second["words"] == [{"start": 3.0, "text": "Good bye"}]


@pytest.mark.parametrize(
    "lines",
    [
        "no json",
        "{}",
        "[1]",
        "[]",
        '[{"text": "x"}]',
        '[{"start": -1, "text": "x"}]',
        '[{"start": NaN, "text": "x"}]',
        '[{"start": 1e9, "text": "x"}]',
        '[{"start": "1", "text": "x"}]',
        '[{"start": 1, "text": " "}]',
        '[{"start": 1, "text": "[00:02.00] x"}]',
        '[{"start": null, "text": "[00:02.00] x"}]',
        '[{"start": 1, "text": "x"}, {"start": null, "text": "y"}]',
    ],
)
def test_what_cannot_be_saved_changes_nothing(cfg: MusicConfig, run: Run, lines: str) -> None:
    song = mp3(cfg.tracks_dir, NAME)
    write(song, [LyricLine(1000, "Before")], cfg.playlists_dir)
    before = everything(song)
    run("lyrics", "edit", NAME, "--lines", lines, code=2)
    run("--dry-run", "lyrics", "edit", NAME, "--lines", json.dumps(LINES))
    run("--dry-run", "lyrics", "remove", NAME)
    assert everything(song) == before and not (cfg.state_dir / FILENAME).exists()


def test_new_lyrics_from_a_file_and_from_stdin(
    cfg: MusicConfig, run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mp3(cfg.tracks_dir, NAME)
    file = tmp_path / "new.lrc"
    file.write_text("[ti:One]\n[00:02.00]<00:02.00>From <00:02.50>a file\n", encoding="utf-8")
    run("lyrics", "edit", NAME, "--from", str(file))
    [line] = run("lyrics", "read", NAME)["lines"]
    assert line["text"] == "From a file" and [word["start"] for word in line["words"]] == [2.0, 2.5]
    monkeypatch.setattr("sys.stdin", io.StringIO("No times\n\nat all\n"))
    run("lyrics", "edit", NAME, "--from", "-")
    assert [line["text"] for line in run("lyrics", "read", NAME)["lines"]] == ["No times", "", "at all"]
    run("lyrics", "edit", NAME, code=2)
    run("lyrics", "edit", NAME, "--from", str(tmp_path / "gone.lrc"), code=2)
    run("lyrics", "fix", NAME, "--from", str(file), code=2)


def test_removed_lyrics_come_back_only_when_this_song_is_named(
    cfg: MusicConfig, run: Run, asked: list[str]
) -> None:
    for file in cfg.tracks_dir.iterdir():
        file.unlink()
    song, other = mp3(cfg.tracks_dir, NAME), mp3(cfg.tracks_dir, "Beta - Two.mp3")
    write(song, [LyricLine(1000, "Wrong")], cfg.playlists_dir)
    run("lyrics", "remove", NAME)
    assert run("lyrics", "fix")["by_hand"] == [NAME]
    assert run("lyrics", "fix", NAME, other.name)["by_hand"] == [NAME] and read(song).kind == "none"
    run("lyrics", "fix", NAME)
    assert read(song).lines == FOUND.lines
    told = run("lyrics", "read", NAME)
    assert (told["origin"], told["origin_in_words"]) == ("lrclib", "Found on lrclib")
    run("undo", "--lyrics", NAME)
    assert read(song).lines == [LyricLine(1000, "Wrong")]


def test_an_edit_that_comes_while_a_source_is_asked_stays(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    song = mp3(cfg.tracks_dir, NAME)

    class Slow:
        name = "slow"
        provides_words = True

        def fetch(self, query: TrackQuery) -> FetchedLyrics:
            by_hand.edit(cfg, song, [Line(None, "Mine, without times")])
            return FOUND

    monkeypatch.setitem(LYRIC_SOURCES._items, "lrclib", Slow())
    assert fix(cfg, [song], FixOptions()).fetched == 0
    assert read(song).plain.strip() == "Mine, without times" and not words_path(song).exists()


def test_adding_the_song_again_brings_no_removed_lyrics_back(
    cfg: MusicConfig, run: Run, tmp_path: Path
) -> None:
    song, folder = mp3(cfg.tracks_dir, NAME), tmp_path / "more"
    write(song, [LyricLine(1000, "Wrong")], cfg.playlists_dir)
    folder.mkdir()
    for path in (song, sidecar(song)):
        shutil.copy2(path, folder / path.name)
    run("lyrics", "remove", NAME)
    add(cfg, str(folder), "move")
    assert read(song).kind == "none"


def test_what_is_known_of_lyrics_goes_to_the_file_that_stays(cfg: MusicConfig) -> None:
    edited, removed = mp3(cfg.tracks_dir, NAME), mp3(cfg.tracks_dir, "Beta - Two.mp3")
    kept = mp3(cfg.tracks_dir, "Alpha - One (2).mp3")
    write(removed, [LyricLine(1000, "Wrong")], cfg.playlists_dir)
    by_hand.edit(cfg, edited, from_lrc("[00:01.00]Mine\n"))
    by_hand.remove(cfg, removed)
    _copy_lyrics(cfg, {edited.name: kept.name})
    assert Origins(cfg.state_dir).of(kept) == "edited"
    _copy_lyrics(cfg, {edited.name: removed.name})
    assert read(removed).kind == "none"


def test_a_write_that_fails_is_as_if_it_never_was(
    cfg: MusicConfig, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    song = mp3(cfg.tracks_dir, NAME)
    write(song, [LyricLine(1000, "Before")], cfg.playlists_dir)
    before = everything(song)

    def refuse(*_: object) -> None:
        raise PermissionError("no")

    monkeypatch.setattr("tarab.core.rewriting.replace", refuse)
    run("lyrics", "remove", NAME, code=1)
    assert everything(song) == before and run("lyrics", "read", NAME)["can_undo"] is False


def test_a_damaged_note_is_no_empty_one(cfg: MusicConfig, run: Run) -> None:
    """Otherwise the next `fix` would overwrite what was edited."""
    song = mp3(cfg.tracks_dir, NAME)
    cfg.state_dir.mkdir(exist_ok=True)
    (cfg.state_dir / FILENAME).write_text('{"Alpha - One.mp3": {"name": "edited"}}', encoding="utf-8")
    assert "is damaged" in run("lyrics", "fix", code=1)
    assert run("show", NAME)["lyrics_from"] == ""
    assert read(song).kind == "none"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("[ar:x]\n\n[00:01.00]a\nno time here\n[00:03.00]b", "Line 4 has no time"),
        ("[00:01.00]a\n[Chorus]\n[00:03.00]b", "Line 2 has no time"),
        ("[00:01.00]a\nbefore [00:02.00]after", "Line 2 has a time behind"),
        ("[00:01.00]one [00:02.00]two", "Line 1 has a time behind"),
    ],
)
def test_a_line_that_would_be_lost_is_named(
    cfg: MusicConfig, run: Run, capsys: pytest.CaptureFixture[str], tmp_path: Path, text: str, said: str
) -> None:
    song = mp3(cfg.tracks_dir, NAME)
    write(song, [LyricLine(1000, "Before")], cfg.playlists_dir)
    before, file = everything(song), tmp_path / "new.lrc"
    file.write_text(text, encoding="utf-8")
    assert said in run("lyrics", "edit", NAME, "--from", str(file), code=2)
    assert said in run("lyrics", "edit", NAME, "--text", text, code=2)
    main(["-c", str(cfg.path), "--json", "lyrics", "edit", "--text", text, "--", NAME])
    assert json.loads(capsys.readouterr().out)["error"]["line"] == int(said.split()[1])
    assert everything(song) == before


def test_heads_empty_lines_repeats_and_thousandths_are_no_mistakes(cfg: MusicConfig) -> None:
    song = mp3(cfg.tracks_dir, NAME)
    by_hand.edit(
        cfg,
        song,
        from_lrc("\ufeff[ar:x]\n[#:y]\n\n[00:12.345]One\n[00:01.00] [00:20.00]Chorus\n[00:30.00]\n"),
    )
    assert read(song).lines == [
        LyricLine(1000, "Chorus"),
        LyricLine(12340, "One"),
        LyricLine(20000, "Chorus"),
        LyricLine(30000, ""),
    ]


def test_an_edited_text_keeps_the_times_of_the_words_that_are_the_same(cfg: MusicConfig, run: Run) -> None:
    """The first line is moved by a second, a word of the second is another one now, and of the chorus each has its own."""
    song = mp3(cfg.tracks_dir, NAME)
    timed = ((1000, "Put it "), (3000, "Bad "), (5000, "La "), (9000, "La "))
    words_path(song).write_text(
        "".join(
            f"[00:0{ms // 1000}.00]<00:0{ms // 1000}.00>{word}<00:0{ms // 1000}.50>on\n" for ms, word in timed
        )
    )
    write(song, [LyricLine(ms, f"{word}on") for ms, word in timed], cfg.playlists_dir)
    told = run("lyrics", "read", NAME)
    assert told["text"] == "[00:01.00] Put it on\n[00:03.00] Bad on\n[00:05.00] La on\n[00:09.00] La on"
    assert told["text_with_words"].startswith("[00:01.00] <00:01.00>Put it <00:01.50>on\n")
    for text in (told["text"], told["text_with_words"]):
        run("lyrics", "edit", NAME, "--text", text)
        assert run("lyrics", "read", NAME)["lines"][:3] == told["lines"][:3]
    text = told["text"].replace("[00:01.00]", "[00:02.00]").replace("Bad", "Good")
    run("lyrics", "edit", NAME, "--text", text)
    starts = [[word["start"] for word in line["words"]] for line in run("lyrics", "read", NAME)["lines"]]
    assert starts == [[2.0, 2.5], [3.0, 3.5], [5.0, 5.5], [9.0, 9.5]]


def test_a_text_without_times_comes_back_as_it_is(cfg: MusicConfig, run: Run) -> None:
    mp3(cfg.tracks_dir, NAME)
    run("lyrics", "edit", NAME, "--text", "One\n\nTwo")
    assert run("lyrics", "read", NAME)["text"] == "One\n\nTwo"
    run("lyrics", "edit", NAME, "--text", "One", "--lines", "[]", code=2)


def test_the_undo_of_lyrics_goes_with_no_playlist_and_changes_none(cfg: MusicConfig, run: Run) -> None:
    song = mp3(cfg.tracks_dir, NAME)
    from_a_file(song, cfg)
    run("playlist", "create", "Mix")
    run("playlist", "create", "Gym")
    run("lyrics", "remove", NAME)
    for more in (["Mix"], ["Mix", "Gym"], ["--list"], ["--tags", NAME], ["--theme"]):
        assert "--" in run("undo", "--lyrics", NAME, *more, code=2)
    assert read(song).kind == "none"
    run("undo", "--lyrics", NAME)
    assert read(song).kind != "none" and {row["name"] for row in run("list", "--playlists")} >= {"Mix", "Gym"}

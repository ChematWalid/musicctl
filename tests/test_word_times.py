"""The times of words in lyrics that somebody edits."""

from __future__ import annotations

from pathlib import Path

import pytest

from tarab.errors import LineError
from tarab.lyrics.told import as_text, checked, from_edited, lines_of
from tarab.lyrics.words import parse_enhanced
from tarab.lyrics.words_kept import kept_words

ENGLISH = "[00:01.00]<00:01.00>Put <00:01.50>the <00:02.00>ketle <00:02.50>on"
ARABIC = "[00:01.00]<00:01.00>يا <00:01.50>ليل <00:02.00>يا <00:02.50>عين"
CHINESE = "[00:01.00]<00:01.00>月<00:01.50>亮<00:02.00>代<00:02.50>表"
SYLLABLES = "[00:01.00]<00:01.00>Ket<00:01.50>tle <00:02.00>on"


@pytest.mark.parametrize(
    ("line", "text", "found"),
    [
        (ENGLISH, "Put the kettle on", [(1000, "Put "), (1500, "the "), (2000, "kettle "), (2500, "on")]),
        (ENGLISH, "Put ketle on", [(1000, "Put "), (2000, "ketle "), (2500, "on")]),
        (ENGLISH, "the ketle on", [(1500, "the "), (2000, "ketle "), (2500, "on")]),
        (
            ENGLISH,
            "Now put the big ketle on",
            [(1000, "Now put "), (1500, "the big "), (2000, "ketle "), (2500, "on")],
        ),
        (
            ENGLISH,
            "Put the ketle on now",
            [(1000, "Put "), (1500, "the "), (2000, "ketle "), (2500, "on now")],
        ),
        (ENGLISH, "Another song", []),
        (ARABIC, "يا ليلي يا عين", [(1000, "يا "), (1500, "ليلي "), (2000, "يا "), (2500, "عين")]),
        (CHINESE, "月光代表", [(1000, "月"), (1500, "光"), (2000, "代"), (2500, "表")]),
        (SYLLABLES, "Kettle in", [(1000, "Ket"), (1500, "tle "), (2000, "in")]),
    ],
)
def test_a_corrected_line_keeps_the_times_of_its_words(
    line: str, text: str, found: list[tuple[int, str]]
) -> None:
    (before,) = parse_enhanced(line)
    assert [(word.ms, word.text) for word in kept_words(before, before.ms, text)] == found


def test_a_line_that_is_corrected_and_moved_takes_them_along() -> None:
    before = parse_enhanced(f"{ENGLISH}\n[00:09.00]<00:09.00>And <00:09.50>wait\n")
    lines = checked(from_edited("[00:03.00] Put the kettle on\n[00:09.00] And wait", before), before)
    assert [word.ms for word in lines[0].words] == [3000, 3500, 4000, 4500]
    assert lines[1].words == before[1].words


def test_the_text_with_times_of_words_comes_back_as_it_was(tmp_path: Path) -> None:
    song = tmp_path / "a.mp3"
    (tmp_path / "a.words.lrc").write_text(f"{ENGLISH}\n{SYLLABLES.replace('[00:01', '[00:04')}\n", "utf-8")
    text = as_text(lines_of(song), with_words=True)
    assert text.splitlines()[0] == ENGLISH.replace("]", "] ", 1)
    before = parse_enhanced((tmp_path / "a.words.lrc").read_text("utf-8"))
    assert [line.words for line in from_edited(text, before)] == [line.words for line in before]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("[00:01.00] <00:01.00>One <00:01.80>two", [(1000, "One "), (1800, "two")]),
        ("[00:01.00] <00:01.00>One two", [(1000, "One two")]),
        ("[00:01.00] One <00:01.80>two", [(1000, "One "), (1800, "two")]),
        ("[00:01.00] One two", []),
    ],
)
def test_times_of_words_are_what_was_written(text: str, found: list[tuple[int, str]]) -> None:
    """Also when they were all taken out of a line, while another one shows its own."""
    before = parse_enhanced("[00:01.00]<00:01.00>One <00:01.50>two\n[00:05.00]<00:05.00>Three\n")
    line = checked(from_edited(f"{text}\n[00:05.00] <00:05.00>Three", before), before)[0]
    assert [(word.ms, word.text) for word in line.words] == found


def test_times_of_words_that_run_backwards_are_refused_with_their_line() -> None:
    before = parse_enhanced("[00:01.00]<00:01.00>One <00:00.50>two\n")
    untouched = "[00:01.00] <00:01.00>One <00:00.50>two"
    assert from_edited(untouched, before)
    with pytest.raises(LineError, match="Line 2 has words") as refused:
        from_edited(f"{untouched}\n[00:03.00] <00:03.50>Three <00:03.10>four", before)
    assert refused.value.line == 2


def test_a_second_time_in_front_is_no_word() -> None:
    (line,) = parse_enhanced("[00:01.00][00:09.00]<00:01.00>One <00:01.50>two")
    assert [word.text for word in line.words] == ["One ", "two"]

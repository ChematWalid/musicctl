"""
Every error and warning has an action, or a line in `errors_without_action.txt` under the reason why it has none.

A line is `FILE FUNCTION HOW-MANY`, so that other words for a message need no change there.
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

from tests.errors_in_code import Place, counted, without_action

TABLE = Path(__file__).parent / "errors_without_action.txt"
ANSWERS = ("By itself", "Message only", "No button yet")


def _table() -> Counter[Place]:
    known: Counter[Place] = Counter()
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            file, function, number = line.split(" ")
            known[file, function] += int(number)
    return known


def test_every_error_has_an_action_or_a_reason() -> None:
    texts = without_action()
    new = counted() - _table()
    assert {place: [ast.unparse(call) for call in texts[place]] for place in new} == {}, (
        "Give it an action, or a line in errors_without_action.txt under the reason why it has none"
    )


def test_no_line_is_about_what_is_gone() -> None:
    assert _table() - counted() == Counter()


def test_every_group_says_why() -> None:
    groups = [line for line in TABLE.read_text(encoding="utf-8").splitlines() if line.startswith("#")]
    assert groups and all(line[2:].partition(": ")[0] in ANSWERS and ": " in line for line in groups)

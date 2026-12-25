"""
One part of all tests, for computers that share them: `python -m pytest -p tests.parts --part 1/3`.

Each test is in exactly one part, whatever is new: they are dealt out like cards, in the order of their names.
"""

from __future__ import annotations

import pytest


def share(value: str) -> tuple[int, int]:
    """`1/3` is the first of three."""
    part, of = map(int, value.split("/"))
    if not 1 <= part <= of:
        raise ValueError(value)
    return part, of


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--part", type=share, default=(1, 1), help="only this part of the tests, such as 1/3")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    part, of = config.getoption("--part")
    mine = set(sorted(item.nodeid for item in items)[part - 1 :: of])
    config.hook.pytest_deselected(items=[item for item in items if item.nodeid not in mine])
    items[:] = [item for item in items if item.nodeid in mine]

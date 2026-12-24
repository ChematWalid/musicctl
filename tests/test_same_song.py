"""Which search result is the same recording."""

from __future__ import annotations

import pytest

from musicctl.core.same_song import Recording, difference, of_label

TIDE = Recording("Tide", ("Juno Reed",), 200)


@pytest.mark.parametrize(
    ("wanted", "found"),
    [
        (TIDE, Recording("Tide", ("Juno Reed",), 204)),
        (TIDE, Recording("TIDE (Official Audio)", ("Juno Reed", "Mira Vale"), 200)),
        (TIDE, Recording("Tide (feat. Mira Vale)", ("Juno Reed",), 200)),
        (TIDE, Recording("Tide - 2011 Remaster", ("Juno Reed",), 200)),
        (Recording("Tide (Live)", ("Juno Reed",)), Recording("Tide (live)", ("Juno Reed",))),
        (Recording("Live Forever", ("Juno Reed",)), Recording("Live Forever", ("Juno Reed",))),
        (Recording("Tide", ("Reed & Vale",)), Recording("Tide", ("Reed", "Vale"))),
        (Recording("Tide", ("Reed", "Vale")), Recording("Tide", ("Reed & Vale",))),
        (Recording("Tide", ("Juno Reed, Mira Vale",)), Recording("Tide", ("Juno Reed",))),
        (
            Recording("\u0623\u063a\u0646\u064a\u0629", ("\u0645\u064a\u0631\u0627",)),
            Recording("\u0627\u063a\u0646\u064a\u0647", ("\u0645\u064a\u0631\u0627",)),
        ),
        (Recording("???", ("Juno Reed",)), Recording("???", ("Juno Reed",))),
        (TIDE, Recording("Tide", ("Juno Reed",), 0)),
        (
            Recording("Tide", ("Juno Reed",), 0, "Live at Sea"),
            Recording("Tide", ("Juno Reed",), 0, "Live at Sea"),
        ),
        (TIDE, Recording("Tide", ("Juno Reed",), 200, "Deliverance")),
    ],
)
def test_the_same(wanted: Recording, found: Recording) -> None:
    assert difference(wanted, found) == ""


@pytest.mark.parametrize(
    ("found", "why"),
    [
        (Recording("Tides", ("Juno Reed",), 200), "title"),
        (Recording("Tide Alone", ("Juno Reed",), 200), "title"),
        (Recording("Tide", ("Mira Vale",), 200), "artist"),
        (Recording("Tide", ("Juno Reedman",), 200), "artist"),
        (Recording("Tide", ("Juno Reed",), 235), "35 seconds longer"),
        (Recording("Tide", ("Juno Reed",), 150), "50 seconds shorter"),
        (Recording("Tide (Live)", ("Juno Reed",), 200), "“live”"),
        (Recording("Tide (Official Live Video)", ("Juno Reed",), 200), "“live”"),
        (Recording("Tide (feat. Mira Vale) (Audio, sped up)", ("Juno Reed",), 200), "“spedup”"),
        (Recording("Tide - Acoustic", ("Juno Reed",), 200), "“acoustic”"),
        (Recording("Tide", ("Juno Reed",), 200, "Live at Sea"), "“live”"),
        (Recording("???", ("Juno Reed",), 200), "title"),
    ],
)
def test_not_the_same(found: Recording, why: str) -> None:
    assert why in difference(TIDE, found)


def test_a_label() -> None:
    assert of_label("Juno Reed - Tide - Part 2", 5) == Recording("Tide - Part 2", ("Juno Reed",), 5)
    assert of_label("Tide") == Recording("Tide")

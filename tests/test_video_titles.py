"""
Which video on YouTube is a song, by the titles and channels that people give them there.

The tables decide how strict the comparison is: what is right today must still be found.
"""

from __future__ import annotations

import pytest

from musicctl.core.same_song import Recording
from musicctl.download.video_titles import NAMES_IN_OTHER_LETTERS, OTHER_LETTERS, Video, difference_of, pick

TIDE = Recording("Tide", ("Juno Reed",), 200)
MIRA, BAHR = "\u0645\u064a\u0631\u0627 \u0641\u0627\u0644", "\u0628\u062d\u0631"
ARABIC = Recording(BAHR, (MIRA,), 200)
OFFICIAL = "\u0627\u0644\u0641\u064a\u062f\u064a\u0648 \u0627\u0644\u0631\u0633\u0645\u064a"
EXCLUSIVE = "\u062d\u0635\u0631\u064a\u0627\u064b"
CONCERT = "\u062d\u0641\u0644\u0629"

RIGHT = [
    ("Tide", "Juno Reed - Topic"),
    ("Tide", "Juno Reed"),
    ("Tide (Official Video)", "Juno Reed"),
    ("Tide", "JunoReedVEVO"),
    ("Tide [Official Audio]", "Juno Reed Official"),
    ("Tide (feat. Mira Vale)", "Juno Reed - Topic"),
    ("Tide (2011 Remaster)", "Juno Reed - Topic"),
    ("Juno Reed - Tide", "Some Label"),
    ("Juno Reed - Tide (Official Video)", "Some Label"),
    ("Juno Reed - Tide (Official Music Video)", "Juno Reed"),
    ("Juno Reed - Tide [Official Music Video] [4K]", "Some Label"),
    ("Juno Reed - Tide (Official Video) HD", "Some Label"),
    ("Juno Reed - Tide (Lyrics)", "Lyrics Channel"),
    ("Juno Reed - Tide (Official Lyric Video)", "Juno Reed"),
    ("Juno Reed - Tide | Lyrics", "Lyrics Channel"),
    ("Juno Reed - Tide lyrics", "Lyrics Channel"),
    ("Juno Reed - Tide with lyrics", "Lyrics Channel"),
    ("Juno Reed - Tide (Audio)", "Some Label"),
    ("Juno Reed - Tide Official Audio", "Some Label"),
    ("Juno Reed - Tide HQ", "somebody"),
    ("Juno Reed - Tide (HD Remastered)", "somebody"),
    ("Juno Reed - Tide (Remastered 2011)", "Juno Reed"),
    ("Juno Reed - Tide - 2011 Remaster", "Juno Reed"),
    ("Juno Reed - Tide (2004)", "somebody"),
    ("Juno Reed - Tide (Official Visualizer)", "Juno Reed"),
    ("Juno Reed - Tide (Explicit)", "Juno Reed"),
    ("Juno Reed - Tide (Album Version)", "somebody"),
    ("Juno Reed - Tide (Original Mix)", "Some Label"),
    ("Tide - Single Version", "Juno Reed"),
    ("Tide - From the film Harbour", "Juno Reed"),
    ("Tide - 2011 Remaster", "Juno Reed, Mira Vale"),
    ("Juno Reed - Tide (prod. by Somebody)", "Juno Reed"),
    ("Juno Reed - Tide (from the album Harbour)", "Juno Reed"),
    ("Juno Reed - Tide #junoreed #tide", "Juno Reed"),
    ("Juno Reed \u2013 Tide", "Some Label"),
    ("Juno Reed: Tide", "Some Label"),
    ("Juno Reed | Tide | Official Video", "Some Label"),
    ("Juno Reed \u201cTide\u201d Official Video", "Some Label"),
    ("Tide - Juno Reed", "somebody"),
    ("JUNO REED - TIDE", "somebody"),
    ("Juno Reed Tide", "somebody"),
    ("Juno Reed feat. Mira Vale - Tide (Official Video)", "Some Label"),
    ("Juno Reed ft. Mira Vale - Tide", "Some Label"),
    ("Juno Reed - Tide ft. Mira Vale", "Some Label"),
    ("Juno Reed - Tide ft Mira Vale (Official Video)", "Some Label"),
    ("Juno Reed - Tide (feat. Mira Vale) [Official Video]", "Some Label"),
    ("Juno Reed & Mira Vale - Tide", "Some Label"),
    ("Juno Reed, Mira Vale - Tide", "Some Label"),
    ("Juno Reed x Mira Vale - Tide", "Some Label"),
    ("Juno Reed - Tide (\u30bf\u30a4\u30c9)", "Some Label"),
]

WRONG = [
    ("Tide", "Mira Vale - Topic", "artist"),
    ("Tide", "somebody", "artist"),
    ("Tides", "Juno Reed - Topic", "title"),
    ("Juno Reed - Tide Alone", "somebody", "title"),
    ("Juno Reed - High Tide", "somebody", "title"),
    ("Juno Reed - Harbour", "Juno Reed", "title"),
    ("Mira Vale - Tide", "somebody", "artist"),
    ("Juno Reed - Tide (Live)", "Juno Reed", "live"),
    ("Juno Reed - Tide (Official Live Video)", "Juno Reed", "live"),
    ("Juno Reed - Tide | Live at the Sea", "somebody", "live"),
    ("Juno Reed - Tide (Mira Vale Remix)", "somebody", "remix"),
    ("Juno Reed - Tide (Cover)", "somebody", "cover"),
    ("Juno Reed - Tide (Cover by Mira Vale)", "somebody", "cover"),
    ("Tide - Juno Reed (Acoustic Cover)", "somebody", "acoustic"),
    ("Juno Reed - Tide (Karaoke Version)", "somebody", "karaoke"),
    ("Juno Reed - Tide (Official Instrumental)", "somebody", "instrumental"),
    ("Juno Reed - Tide (slowed + reverb)", "somebody", "reverb"),
    ("Juno Reed - Tide (Sped Up)", "somebody", "spedup"),
    ("Juno Reed - Tide [1 Hour Loop]", "somebody", "hour"),
    ("Juno Reed - Tide 1 hour", "somebody", "hour"),
    ("Juno Reed Mix - Tide, Harbour and more", "somebody", "mix"),
    ("Juno Reed - Harbour (Full Album)", "somebody", "album"),
    ("Reaction to Juno Reed - Tide", "somebody", "reaction"),
    ("Juno Reed - Tide (Guitar Tutorial)", "somebody", "tutorial"),
    ("Juno Reed - Tide #shorts", "Juno Reed", "shorts"),
    ("Juno Reed - Tide (Teaser)", "Juno Reed", "teaser"),
    ("Juno Reed - Tide (\u30e9\u30a4\u30d6)", "somebody", "\u30e9\u30a4\u30d6"),
]

ARABIC_RIGHT = [
    (BAHR, f"{MIRA} - Topic"),
    (BAHR, MIRA),
    (f"{MIRA} - {BAHR}", "Some Label"),
    (f"{BAHR} - {MIRA}", "Some Label"),
    (f"{MIRA} {BAHR}", "somebody"),
    (f"{MIRA} - {BAHR} ({OFFICIAL})", "Some Label"),
    (f"{MIRA} - {BAHR} | {OFFICIAL} 2024", "Some Label"),
    (f"{MIRA} - {BAHR} ({EXCLUSIVE}) | 2024", "Some Label"),
    (f"{MIRA} - {BAHR} | Mira Vale - Bahr", "Some Label"),
    (f"Mira Vale - Bahr | {MIRA} - {BAHR} (Official Video) [4K]", "Some Label"),
    (f"{BAHR} Bahr - {MIRA} Mira Vale (Official Video)", "Some Label"),
]
ARABIC_WRONG = [
    (f"{MIRA} - {BAHR} | {CONCERT} 2024", CONCERT),
    (f"{MIRA} - {BAHR} | Mira Vale - Bahr (Live)", "live"),
    (f"{MIRA} - {BAHR} {BAHR}", "title"),
    (f"{MIRA} - {BAHR} | Mira Vale 1 hour", "hour"),
]


@pytest.mark.parametrize(("title", "channel"), RIGHT)
def test_right(title: str, channel: str) -> None:
    assert difference_of(TIDE, Video("x", title, channel, 201)) == ""


@pytest.mark.parametrize(("title", "channel", "why"), WRONG)
def test_wrong(title: str, channel: str, why: str) -> None:
    assert why in difference_of(TIDE, Video("x", title, channel, 201))


@pytest.mark.parametrize(("title", "channel"), ARABIC_RIGHT)
def test_arabic(title: str, channel: str) -> None:
    assert difference_of(ARABIC, Video("x", title, channel, 201)) == ""


@pytest.mark.parametrize(("title", "why"), ARABIC_WRONG)
def test_arabic_wrong(title: str, why: str) -> None:
    assert why in difference_of(ARABIC, Video("x", title, "somebody", 201))


@pytest.mark.parametrize(
    ("artist", "title", "video", "channel"),
    [
        ("Juno Reed", "Video", "Juno Reed - Video", "somebody"),
        ("Juno Reed", "Lyrics", "Juno Reed - Lyrics (Official Video)", "somebody"),
        ("Juno Reed", "Live and Learn", "Juno Reed - Live and Learn (Audio)", "somebody"),
        ("Juno Reed", "Tide (Live)", "Juno Reed - Tide (Live)", "somebody"),
        (
            "Juno Reed",
            "Tide (Mira Vale Remix)",
            "Juno Reed - Tide (Mira Vale Remix) [Official Audio]",
            "somebody",
        ),
        ("The Reeds", "Tide", "Reeds - Tide", "somebody"),
        ("Reeds", "Tide", "Tide", "The Reeds - Topic"),
        ("Mix & Loop", "Tide", "Mix & Loop - Tide", "somebody"),
        ("Juno Reed", "1999", "Juno Reed - 1999 (Official Video)", "somebody"),
        ("Juno Reed", "Tide - Part 2", "Juno Reed - Tide - Part 2", "somebody"),
        ("Bj\u00f6rk Reed", "J\u00f3ga", "Bjork Reed - Joga", "somebody"),
        ("Mira Vale", "Tide", "Juno Reed - Tide (feat. Mira Vale)", "Juno Reed & Mira Vale"),
    ],
)
def test_names_that_look_like_additions(artist: str, title: str, video: str, channel: str) -> None:
    assert difference_of(Recording(title, (artist,)), Video("x", video, channel, 200)) == ""


@pytest.mark.parametrize(
    ("asked", "title", "channel", "fits"),
    [
        ("juno reed tide", "Juno Reed - Tide (Official Video)", "somebody", True),
        ("tide juno reed", "Tide", "Juno Reed - Topic", True),
        ("juno tide lyrics", "Juno Reed - Tide (Lyrics)", "somebody", True),
        ("tide", "Tide", "Juno Reed - Topic", True),
        ("juno reed tide", "Juno Reed - Tide (Live)", "somebody", False),
        ("juno reed tide live", "Juno Reed - Tide (Live)", "somebody", True),
        ("juno reed tide", "Juno Reed - High Tide", "somebody", False),
        ("juno reed tide", "Mira Vale - Tide", "somebody", False),
        (f"{MIRA} {BAHR}", f"{MIRA} - {BAHR} | Mira Vale - Bahr", "somebody", True),
    ],
)
def test_words_without_a_dash(asked: str, title: str, channel: str, fits: bool) -> None:
    assert (difference_of(Recording(asked), Video("x", title, channel, 200)) == "") is fits


def test_length() -> None:
    video = Video("x", "Juno Reed - Tide", "somebody", 235)
    assert "35 seconds longer" in difference_of(TIDE, video)
    assert difference_of(Recording("Tide", ("Juno Reed",)), video) == ""


def test_the_surest_is_taken() -> None:
    other = Video("a", "Juno Reed - Tide", "somebody", 200)
    own, topic = (
        Video("b", "Tide (Official Video)", "Juno Reed", 200),
        Video("c", "Tide", "Juno Reed - Topic", 200),
    )
    assert pick(TIDE, [other, own, topic])[0] == [topic, own, other]


def test_a_mix_of_an_hour_when_the_length_is_not_known() -> None:
    """A mix that is asked for is taken; and a long video of a song without a known length is no mix."""
    unknown = Recording("Tide", ("Juno Reed",))
    mix, live = (
        Video("a", "Juno Reed - Tide", "somebody", 3700),
        Video("b", "Juno Reed - Tide", "somebody", 0),
    )
    song = Video("c", "Juno Reed - Tide", "somebody", 200)
    assert pick(unknown, [mix, live, song])[0] == [song]
    found, reasons = pick(unknown, [mix, live])
    assert found == [] and "1:01:40" in reasons[0] and "length" in reasons[1]
    long = Recording("Tide", ("Juno Reed",), 3700)
    assert pick(long, [mix])[0] == [mix]
    assert pick(unknown, [Video("d", "Tide", "Juno Reed - Topic", 1500)])[0]


LATIN = Recording("Bahr", ("Mira Vale",), 200)
MIXED = Recording(BAHR, ("Mira Vale",), 200)
UNKNOWN = Recording("Bahr", ("Mira Vale",))


@pytest.mark.parametrize(
    ("wanted", "title", "channel", "seconds", "why"),
    [
        (LATIN, BAHR, "Mira Vale - Topic", 200, OTHER_LETTERS),
        (LATIN, f"{BAHR} (Official Video) [4K]", "Mira Vale", 200, OTHER_LETTERS),
        (LATIN, f"{BAHR} ({OFFICIAL})", "Mira Vale", 200, OTHER_LETTERS),
        (LATIN, f"Mira Vale - {BAHR}", "Some Label", 200, OTHER_LETTERS),
        (UNKNOWN, BAHR, "Mira Vale", 200, OTHER_LETTERS),
        (MIXED, "Bahr", "Mira Vale - Topic", 200, OTHER_LETTERS),
        (MIXED, "Mira Vale - Bahr (Official Video)", "Some Label", 200, OTHER_LETTERS),
        (LATIN, BAHR, "Mira Vale", 260, "60 seconds longer"),
        (LATIN, f"{BAHR} (Live)", "Mira Vale", 200, "it is \u201clive\u201d"),
        (LATIN, BAHR, "Juno Reed", 200, "another title"),
        (LATIN, f"{MIRA} - {BAHR}", MIRA, 200, NAMES_IN_OTHER_LETTERS),
        (LATIN, f"{BAHR} - {MIRA} ({OFFICIAL})", "Some Label", 210, NAMES_IN_OTHER_LETTERS),
        (LATIN, BAHR, f"{MIRA} - Topic", 200, NAMES_IN_OTHER_LETTERS),
        (UNKNOWN, f"{MIRA} - {BAHR}", MIRA, 200, NAMES_IN_OTHER_LETTERS),
        (ARABIC, "Mira Vale - Bahr (Official Video)", "Some Label", 200, NAMES_IN_OTHER_LETTERS),
        (Recording("mira vale bahr"), f"{MIRA} - {BAHR}", MIRA, 200, NAMES_IN_OTHER_LETTERS),
        (LATIN, f"{MIRA} - {BAHR}", MIRA, 260, "60 seconds longer"),
        (LATIN, f"{MIRA} - {BAHR} ({CONCERT})", MIRA, 200, f"it is \u201c{CONCERT}\u201d"),
        (LATIN, f"Juno Reed - {BAHR}", "Some Label", 200, "another title"),
        (LATIN, f"{MIRA} - {BAHR} | Juno Reed - Harbour", MIRA, 200, "another title"),
        (LATIN, f"Mira Vale - Harbour | {BAHR}", "Mira Vale", 200, "another title"),
        (LATIN, "Mira Vale - Baher", "Mira Vale", 200, "another title"),
        (
            Recording("B\u1ea1hr", ("Mira Vale",), 200),
            "Mira Vale - Harbour",
            "Mira Vale",
            200,
            "another title",
        ),
    ],
)
def test_titles_in_other_letters(wanted: Recording, title: str, channel: str, seconds: int, why: str) -> None:
    """
    What is known to differ says more than the letters do, also when the artist cannot be compared either.

    A title that is there in the same letters is compared, and a spelling of it is not guessed.
    """
    assert difference_of(wanted, Video("x", title, channel, seconds)) == why


@pytest.mark.parametrize(
    ("wanted", "videos", "taken"),
    [
        (LATIN, [(BAHR, f"{MIRA} - Topic", 200)], []),
        (LATIN, [(BAHR, "Mira Vale - Topic", 203)], [0]),
        (LATIN, [(BAHR, "Mira Vale", 197)], [0]),
        (MIXED, [("Bahr", "Mira Vale", 200)], [0]),
        (LATIN, [(BAHR, "Mira Vale", 206)], []),
        (LATIN, [(BAHR, "Mira Vale", 0)], []),
        (UNKNOWN, [(BAHR, "Mira Vale - Topic", 200)], []),
        (LATIN, [(f"Mira Vale - {BAHR}", "somebody", 200)], []),
        (LATIN, [(BAHR, "Mira Vale - Topic", 200), (f"{BAHR} {BAHR}", "Mira Vale", 202)], []),
        (LATIN, [(BAHR, "Mira Vale", 200), (BAHR, "Mira Vale", 230)], [0]),
        (LATIN, [(BAHR, "Mira Vale", 200), ("Mira Vale - Bahr", "somebody", 220)], [1]),
    ],
)
def test_other_letters_are_taken_only_when_nothing_else_can_be_meant(
    wanted: Recording, videos: list[tuple[str, str, int]], taken: list[int]
) -> None:
    """
    A length alone is not enough, nor one that is far off, nor two videos that fit the same.

    Of two, the one with the nearer length is taken; names in the same letters are surer than both.
    """
    found = [Video(str(i), title, channel, seconds) for i, (title, channel, seconds) in enumerate(videos)]
    assert pick(wanted, found)[0] == [found[i] for i in taken]

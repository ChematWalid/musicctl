"""Arabic shaping and right-to-left layout for terminals without bidi."""

from __future__ import annotations

from musicctl.ui.rtl import visual_line, visual_order


def test_arabic_words_are_joined_and_ordered_right_to_left() -> None:
    # isolated letters -> contextual presentation forms, reversed for left-to-right drawing
    assert visual_line("تملي معاك") == "ﻙﺎﻌﻣ ﻲﻠﻤﺗ"


def test_embedded_english_keeps_its_order() -> None:
    assert visual_line("حبيبي love you") == "love you ﻲﺒﻴﺒﺣ"
    assert visual_line("I said حبيبي today") == "I said ﻲﺒﻴﺒﺣ today"


def test_latin_only_text_is_untouched() -> None:
    assert visual_line("Hello world") == "Hello world"


def test_visual_order_keeps_logical_indices() -> None:
    tokens = visual_order(["انا", "بحبك", "baby"])
    assert [t.index for t in tokens] == [2, 1, 0]
    assert [t.rtl for t in tokens] == [False, True, True]


def test_lam_alef_ligature() -> None:
    assert "ﻻ" in visual_line("لا")


def test_parentheses_are_mirrored_in_right_to_left_text() -> None:
    assert visual_line("(حبيبي) تملي") == "ﻲﻠﻤﺗ (ﻲﺒﻴﺒﺣ)"
    assert visual_line("قلبي ( معاك )") == "( ﻙﺎﻌﻣ ) ﻲﺒﻠﻗ"
    assert visual_line("حبيبي [love]") == "[love] ﻲﺒﻴﺒﺣ"  # left-to-right words keep their brackets


def test_kitty_mode_only_reorders_runs() -> None:
    # kitty shapes and flips Arabic runs itself but lays lines out left to right
    assert visual_line("قلبي معاك (حبيبي)", "kitty") == "قلبي معاك (حبيبي)"
    assert visual_line("حبيبي love you 2024 يا عمري", "kitty") == "يا عمري love you 2024 حبيبي"
    assert visual_line("Hello حبيبي world", "kitty") == "Hello حبيبي world"
    assert visual_line("حبيبي", "off") == "حبيبي"

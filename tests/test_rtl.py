"""Arabic shaping and right-to-left layout for terminals without bidi."""

from __future__ import annotations

from musicctl.ui.rtl import visual_line, visual_order


def test_arabic_words_are_joined_and_ordered_right_to_left() -> None:
    """Letters get the forms that they have beside each other, reversed for drawing from left to right."""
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
    """Words from left to right keep their brackets."""
    assert visual_line("(حبيبي) تملي") == "ﻲﻠﻤﺗ (ﻲﺒﻴﺒﺣ)"
    assert visual_line("قلبي ( معاك )") == "( ﻙﺎﻌﻣ ) ﻲﺒﻠﻗ"
    assert visual_line("حبيبي [love]") == "[love] ﻲﺒﻴﺒﺣ"


def test_kitty_mode_orders_words_and_leaves_letters_to_kitty() -> None:
    """Seen in kitty 0.51.1: it joins and flips the Arabic letters of each word, and nothing else."""
    assert visual_line("قلبي معاك (حبيبي)", "kitty") == "(حبيبي) معاك قلبي"
    assert visual_line("حبيبي love you 2024 يا عمري", "kitty") == "عمري يا love you 2024 حبيبي"
    assert visual_line("Hello حبيبي world", "kitty") == "Hello حبيبي world"
    assert visual_line("حبيبي", "off") == "حبيبي"


def test_kitty_mode_places_attached_punctuation_and_digits() -> None:
    """kitty flips these with the letters. A mark takes no cell, and the widths must match."""
    assert visual_line("حبيبي!", "kitty") == "!حبيبي"
    assert visual_line("(حبيبي معاك", "kitty") == "معاك حبيبي)"
    assert visual_line("حبيبي2024", "kitty") == "2024حبيبي"
    assert visual_line("مرحبا، حبيبي؟", "kitty") == "حبيبي؟ مرحبا،"
    assert visual_line("حُبِّي", "kitty") == "حبي"


def test_kitty_mode_fills_arabic_words_from_the_right() -> None:
    assert [t.rtl for t in visual_order(["انا", "بحبك", "baby"], "kitty")] == [False, True, True]

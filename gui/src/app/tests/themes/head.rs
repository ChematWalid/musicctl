//! What is above the cards: each thing once, the fonts folded, and all of it in sight.

use super::super::gallery::look_in_sizes;
use super::*;

const USUAL: &str = "Fonts: the usual ones";

fn is_open(harness: &Harness<Gui>) -> bool {
    harness.find(Role::ComboBox, "Font of titles").is_some()
}

#[test]
fn each_control_is_there_once_below_the_word_themes() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    harness.click(Role::Button, USUAL);
    harness.settle();
    for (role, name) in [
        (Role::ComboBox, "Light or dark"),
        (Role::ComboBox, "Accent"),
        (Role::Button, "Fonts"),
        (Role::ComboBox, "Font"),
        (Role::ComboBox, "Font of titles"),
        (Role::Heading, "Themes"),
        (Role::Button, "New theme"),
        (Role::Button, "Import…"),
        (Role::RadioButton, "All"),
        (Role::TextInput, "Find a theme"),
        (Role::Heading, "Made for Tarab"),
    ] {
        let found = harness.all(role).into_iter().filter(|it| it.name() == Some(name)).count();
        assert_eq!(found, 1, "{name}");
    }
    let begin = |name| harness.get(Role::Heading, name).rect();
    assert!(begin("Themes").h > begin("Made for Tarab").h, "a group of themes is less than all of them");
}

#[test]
fn the_fonts_are_folded_until_a_search_leads_to_them() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    assert!(!is_open(&harness) && harness.find(Role::Button, USUAL).is_some());
    harness.click(Role::TextInput, "Find a setting");
    harness.type_text("typeface");
    harness.settle();
    harness.click(Role::Link, "Font of titles");
    draw_until(&mut harness, "the fonts", is_open);
    harness.settle();
    assert_eq!(
        harness.focused().and_then(|it| it.name().map(str::to_owned)).as_deref(),
        Some("Font of titles")
    );
    harness.resize(1366, 768);
    harness.settle();
    picture(&harness, "appearance-fonts-open");
    harness.click(Role::Button, "Fonts");
    harness.settle();
    assert!(!is_open(&harness), "it can be closed again");
}

#[test]
fn a_font_with_a_problem_is_in_sight_until_it_is_closed() {
    let (client, mut harness) = start();
    let why = "The font “Gone” is not installed. The usual one is on instead.";
    open_look(&client, &mut harness, listing(|all| all["fonts"] = json!({"problems": {"font": why}})));
    assert!(is_open(&harness));
    harness.click(Role::Button, "Fonts");
    harness.settle();
    assert!(!is_open(&harness));
}

#[test]
fn a_small_window_with_large_text_shows_all_that_filters_the_themes() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    look_in_sizes(&mut harness, "appearance");
    harness.resize(900, 480);
    harness.ctx.set_system_text_scale(1.5);
    harness.settle();
    let bar = harness.get(Role::Button, "Now playing").rect().y;
    for (role, name) in [
        (Role::Button, "New theme"),
        (Role::Button, "Import…"),
        (Role::RadioButton, "Yours"),
        (Role::TextInput, "Find a theme"),
    ] {
        let area = harness.get(role, name).rect();
        assert!(area.bottom() < bar, "{name}: {area:?}, the bar is at {bar}");
    }
}

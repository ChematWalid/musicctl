//! The look of the GUI: the themes, what is hard to read in them, and the editor.

use cpui::Key;

use super::features::{answer, until, until_called};
use super::*;
use crate::look::{Look, Side};
use crate::theme::{colour, written};

mod editing;
mod sharing;

/// The answer of `theme list` after `change`.
fn listing(change: impl FnOnce(&mut Value)) -> Value {
    let mut all: Value = serde_json::from_str(THEMES).unwrap();
    change(&mut all);
    all
}

fn theme_of<'a>(all: &'a mut Value, name: &str) -> &'a mut Value {
    all["themes"].as_array_mut().unwrap().iter_mut().find(|theme| theme["name"] == name).unwrap()
}

/// Turns `name` on in `all`.
fn turn_on(all: &mut Value, name: &str) {
    let values = theme_of(all, name)["values"].clone();
    (all["look"]["theme"], all["look"]["values"]) = (name.into(), values);
}

/// Adds the theme "Mine", a copy of `Paper` with these other values, which is on.
fn mine(changes: &[(&str, Value)], unreadable: Value, corrected: Value) -> Value {
    listing(|all| {
        let mut theme = theme_of(all, "Paper").clone();
        for (key, value) in [("name", "Mine"), ("copied_from", "Paper"), ("stamp", "s1")] {
            theme[key] = value.into();
        }
        theme["own"] = true.into();
        for (key, value) in changes {
            theme["values"][key] = value.clone();
        }
        (theme["unreadable"], theme["corrected"]) = (unreadable.clone(), corrected);
        all["themes"].as_array_mut().unwrap().push(theme);
        turn_on(all, "Mine");
        all["look"]["unreadable"] = unreadable;
    })
}

fn reload(client: &Fake, harness: &mut Harness<Gui>, all: Value) {
    answer(client, "theme list", all);
    harness.app.themes.list.reload();
    draw_until(harness, "the themes", |harness| {
        let list = &harness.app.themes.list;
        !list.is_new() && !list.loading
    });
    harness.settle();
    calls(client);
}

/// Shows the tab "Look".
fn open_look(client: &Fake, harness: &mut Harness<Gui>, all: Value) {
    harness.resize(1200, 2400);
    harness.app.model.show_setting("gui.theme");
    reload(client, harness, all);
}

fn background(harness: &Harness<Gui>) -> String {
    written(harness.ctx.theme().background)
}

fn paper() -> &'static str {
    "Theme Paper"
}

fn background_of(all: &Value, name: &str) -> String {
    let mut all = all.clone();
    theme_of(&mut all, name)["values"]["light.background"].as_str().unwrap().to_owned()
}

#[test]
fn a_click_turns_a_theme_on_at_once_and_undo_brings_the_one_before_back() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    let (all, before) = (listing(|_| {}), background(&harness));
    let on = listing(|all| turn_on(all, "Paper"));
    answer(&client, "theme list", on);
    answer(&client, "theme use", json!({"theme": "Paper"}));
    harness.click(Role::Button, paper());
    harness.frame();
    harness.frame();
    assert_eq!(background(&harness), background_of(&all, "Paper"), "before musicctl answers");
    assert_eq!(until_called(&client, &mut harness, "theme use"), ["theme use -- Paper"]);
    until(&mut harness, "The theme is Paper");
    answer(&client, "theme list", listing(|_| {}));
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo"), ["undo --theme"]);
    draw_until(&mut harness, "the look before", |harness| background(harness) == before);
}

#[test]
fn a_screen_reader_says_the_name_and_which_one_is_on() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|all| turn_on(all, "Paper")));
    let says = |name: &str| harness.get(Role::Button, name).node.description().unwrap_or_default().to_owned();
    assert!(says(paper()).starts_with("Is on. "), "{}", says(paper()));
    assert!(!says("Theme Studio").contains("Is on"));
}

#[test]
fn a_theme_is_turned_on_by_keyboard_and_its_menu_opens() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    tab_to(&mut harness, "Theme musicctl");
    for _ in 0..20 {
        if harness.focused().is_some_and(|it| it.name() == Some(paper())) {
            break;
        }
        harness.key(Key::Right);
        harness.settle();
    }
    harness.key(Key::Enter);
    assert_eq!(until_called(&client, &mut harness, "theme use"), ["theme use -- Paper"]);
}

/// Goes on with Tab until `name` has the keyboard.
fn tab_to(harness: &mut Harness<Gui>, name: &str) {
    for _ in 0..200 {
        harness.key(Key::Tab);
        harness.frame();
        if harness.focused().is_some_and(|it| it.name() == Some(name)) {
            return;
        }
    }
    panic!("{name} cannot be reached");
}

/// The look is kept with the window, so the first frame has it before musicctl answers.
#[test]
fn the_look_from_last_time_is_there_from_the_start() {
    let look = Look { theme: "Paper".into(), ..of("Paper") };
    let [light, dark] = theme::themes(&look, Tint::default(), false);
    assert_ne!(light.background, theme::light(Tint::default()).background);
    let state = serde_json::to_string(&look).unwrap();
    let again: Look = serde_json::from_str(&state).unwrap();
    assert_eq!(theme::themes(&again, Tint::default(), false), [light, dark]);
}

/// The look of a ready-made theme.
fn of(name: &str) -> Look {
    let mut all = listing(|_| {});
    let values = serde_json::from_value(theme_of(&mut all, name)["values"].clone()).unwrap();
    Look { theme: name.into(), values, ..Look::default() }
}

/// What a file says about each field is seen: in the theme, around the page, or where the cover gives the colours.
#[test]
fn every_field_changes_what_is_drawn() {
    let usual = Look::default();
    let drawn = |look: &Look, side: Side| {
        let theme = theme::themed(look, look.worn(side), Tint::default());
        let stage = theme::stage(look, theme, Tint::default());
        format!("{theme:?} {:?} {:?}", theme::shelf(look, &theme), stage.colours)
    };
    let all = listing(|_| {});
    for field in all["fields"].as_array().unwrap() {
        for key in field["keys"].as_array().unwrap().iter().map(|key| key.as_str().unwrap()) {
            let value: Value = match field["kind"].as_str().unwrap() {
                "colour" | "accent" => "#7f3f1f".into(),
                "number" if usual.values[key] == field["max"] => field["min"].clone(),
                "number" => field["max"].clone(),
                _ => field["choices"].as_array().unwrap().last().unwrap()["value"].clone(),
            };
            let mut look = usual.clone();
            look.values.insert(key.into(), value);
            let changed = Side::BOTH.map(|side| drawn(&look, side) != drawn(&usual, side));
            let [light, dark] = [!key.starts_with("dark"), !key.starts_with("light")];
            let wanted = if key == "sides" { [true, false] } else { [light, dark] };
            assert_eq!(changed, wanted, "{key}");
        }
    }
}

#[test]
fn what_a_look_does_not_say_or_says_wrongly_is_as_usual() {
    let usual = theme::themes(&Look::default(), Tint::default(), false);
    let values = [("light.text", json!(3)), ("corners", json!("round")), ("newer", json!(true))];
    let values = values.into_iter().map(|(key, value)| (key.to_owned(), value)).collect();
    let look = Look { values, ..Look::default() };
    assert_eq!(theme::themes(&look, Tint::default(), false), usual);
}

#[test]
fn a_desktop_that_wants_no_motion_is_stronger_than_a_theme() {
    assert!(theme::themes(&of("Studio"), Tint::default(), true).iter().all(|theme| theme.motion == 0.0));
}

#[test]
fn large_text_of_the_desktop_is_added_to_that_of_a_theme() {
    let (client, mut harness) = start();
    reload(&client, &mut harness, listing(|all| turn_on(all, "Living room")));
    let usual = harness.ctx.theme().font_size;
    harness.ctx.set_system_text_scale(1.5);
    harness.settle();
    assert_eq!(harness.ctx.theme().font_size, usual * 1.5);
}

#[test]
fn a_damaged_theme_is_told_with_the_way_to_its_file_and_the_usual_look_is_on() {
    let (client, mut harness) = start();
    let before = background(&harness);
    let why = "The theme 'Night' cannot be used: dark.text must be a colour. The usual look is on instead.";
    reload(&client, &mut harness, listing(|all| all["look"]["problem"] = why.into()));
    assert!(shows(&harness, why));
    assert_eq!(background(&harness), before);
    for name in ["Open the folder", "Choose another look", "Use the usual look"] {
        harness.get(Role::Button, name);
    }
    harness.click(Role::Button, "Choose another look");
    harness.settle();
    assert!(harness.find(Role::Button, paper()).is_some());
    picture(&harness, "themes-damaged");
}

fn unreadable(front: &str, back: &str) -> Value {
    json!([{"side": "light", "key": "light.quiet_text", "words": "Quiet text on the sidebar",
            "colours": [front, back]}])
}

/// The look when musicctl draws one colour of "Mine" as another.
fn corrected() -> Value {
    let mut all =
        mine(&[("light.quiet_text", json!("#aaaaaa"))], json!([]), json!({"light.quiet_text": "#666666"}));
    all["look"]["values"]["light.quiet_text"] = "#666666".into();
    all["look"]["corrections"] = json!([{"side": "light", "key": "light.quiet_text", "label": "Quiet text",
                                         "was": "#aaaaaa", "now": "#666666"}]);
    all
}

#[test]
fn a_correction_is_told_once_and_the_user_can_keep_their_colours() {
    let (client, mut harness) = start();
    reload(&client, &mut harness, corrected());
    let told = "Some colours of Mine were hard to see";
    assert!(shows(&harness, told) && shows(&harness, "Drawn a little lighter or darker: quiet text."));
    assert_eq!(written(harness.ctx.theme().muted_foreground), "#666666");
    picture(&harness, "themes-corrected");
    let kept = mine(&[("light.quiet_text", json!("#aaaaaa"))], unreadable("#aaaaaa", "#eeeeee"), json!({}));
    answer(&client, "theme list", kept);
    harness.click(Role::Button, "Keep my colours");
    let lines = until_called(&client, &mut harness, "theme use");
    assert_eq!(lines, ["theme use --keep-colours -- Mine"]);
    until(&mut harness, "Quiet text on the sidebar is hard to read");
    assert_eq!(written(harness.ctx.theme().muted_foreground), "#aaaaaa");
    picture(&harness, "themes-unreadable");
    answer(&client, "theme list", corrected());
    harness.click(Role::Button, "Correct it");
    let lines = until_called(&client, &mut harness, "theme use");
    assert_eq!(lines, ["theme use --correct-colours -- Mine"]);
    draw_until(&mut harness, "readable", |it| written(it.ctx.theme().muted_foreground) == "#666666");
    harness.advance(Duration::from_secs(60));
    harness.settle();
    assert!(!shows(&harness, told), "not a second time");
}

#[test]
fn a_low_window_names_one_pair_of_colours_so_that_the_page_stays_in_sight() {
    let (client, mut harness) = start();
    let words = ["Text", "Quiet text", "Text on the sidebar"];
    let pairs = words.map(|words| {
        json!({"side": "light", "key": "light.quiet_text", "words": words, "colours": ["#aaaaaa", "#eeeeee"]})
    });
    reload(&client, &mut harness, mine(&[("light.quiet_text", json!("#aaaaaa"))], json!(pairs), json!({})));
    let named = |harness: &Harness<Gui>| {
        words.iter().filter(|words| shows(harness, &format!("{words} is hard to read"))).count()
    };
    until(&mut harness, "Text is hard to read");
    assert_eq!(named(&harness), 3);
    harness.resize(900, 480);
    harness.ctx.set_system_text_scale(1.6);
    harness.settle();
    assert_eq!(named(&harness), 1);
    assert!(shows(&harness, "2 more of this theme"));
    picture(&harness, "themes-unreadable-low");
}

#[test]
fn the_page_says_which_colours_are_corrected() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, corrected());
    assert!(shows(&harness, "Drawn a little lighter or darker in Mine, so that you can see it: quiet text."));
}

#[test]
fn many_themes_are_found_by_kind_and_words() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, mine(&[], json!([]), json!({})));
    harness.resize(1200, 9000);
    let cards = |harness: &Harness<Gui>| {
        let all = harness.all(Role::Button).into_iter();
        all.filter(|it| it.name().is_some_and(|name| name.starts_with("Theme "))).count()
    };
    let list = listing(|_| {});
    let of = |tag: &str| {
        let all = list["themes"].as_array().unwrap().iter();
        all.filter(|it| it["tags"].as_array().unwrap().contains(&tag.into())).count()
    };
    assert_eq!(cards(&harness), list["themes"].as_array().unwrap().len() + 1);
    harness.click(Role::RadioButton, "Yours");
    harness.settle();
    assert_eq!(cards(&harness), 1);
    harness.click(Role::RadioButton, "Pink");
    harness.settle();
    assert_eq!(cards(&harness), of("pink"));
    harness.click(Role::RadioButton, "All");
    harness.click(Role::TextInput, "Find a theme");
    harness.type_text("oled");
    harness.settle();
    assert!(harness.find(Role::Button, "Theme Black").is_some() && cards(&harness) < 4);
    harness.type_text(" nothing");
    harness.settle();
    assert!(shows(&harness, "No theme like that"));
}

#[test]
fn a_side_of_a_theme_is_a_click_in_its_menu() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    answer(&client, "theme list", listing(|all| turn_on(all, "Paper")));
    harness.click(Role::Button, paper());
    until_called(&client, &mut harness, "theme use");
    wait(&mut harness, idle);
    harness.click(Role::Button, "More about Paper");
    harness.settle();
    harness.click(Role::MenuItem, "Use one side");
    harness.settle();
    harness.click(Role::MenuItem, "Always dark");
    let lines = until_called(&client, &mut harness, "theme use");
    assert_eq!(lines, ["theme use --brightness=dark -- Paper"]);
}

#[test]
fn a_warning_that_was_closed_comes_back_only_for_other_colours() {
    let (client, mut harness) = start();
    let with = |front: &str| mine(&[], unreadable(front, "#eeeeee"), json!({}));
    reload(&client, &mut harness, with("#aaaaaa"));
    harness.click(Role::Button, "Leave it so");
    harness.settle();
    reload(&client, &mut harness, with("#aaaaaa"));
    assert!(harness.find(Role::Button, "Leave it so").is_none());
    reload(&client, &mut harness, with("#bbbbbb"));
    assert!(harness.find(Role::Button, "Leave it so").is_some());
}

/// Everything has one colour: what helps is found with Tab alone, has colours of its own, and works.
#[test]
fn the_way_back_is_found_when_everything_has_one_colour() {
    let (client, mut harness) = start();
    let all = listing(|_| {});
    let keys = all["look"]["values"].as_object().unwrap();
    let grey = keys.iter().filter(|(_, value)| colour(value.as_str().unwrap_or("")).is_some());
    let mut grey: Vec<_> = grey.map(|(key, _)| (key.as_str(), json!("#808080"))).collect();
    grey.extend([("light.accent", json!("#808080")), ("dark.accent", json!("#808080"))]);
    reload(&client, &mut harness, mine(&grey, unreadable("#808080", "#808080"), json!({})));
    picture(&harness, "themes-one-colour");
    let area = harness.get(Role::Button, "Use the usual look").rect();
    let shot = harness.snapshot();
    let mut seen = std::collections::BTreeSet::<u32>::new();
    for y in area.y as usize..area.bottom() as usize {
        let row = y * shot.width as usize;
        seen.extend(&shot.pixels[row + area.x as usize..row + area.right() as usize]);
    }
    assert!(seen.len() > 5, "its words are seen: {seen:x?}");
    tab_to(&mut harness, "Use the usual look");
    harness.key(Key::Enter);
    assert_eq!(until_called(&client, &mut harness, "theme use"), ["theme use --usual-fonts -- musicctl"]);
}

#[test]
fn a_key_brings_the_usual_look_back_on_every_page() {
    let (client, mut harness) = start();
    let usual = background(&harness);
    reload(&client, &mut harness, listing(|all| turn_on(all, "Paper")));
    assert_ne!(background(&harness), usual);
    answer(&client, "theme list", listing(|_| {}));
    harness.shortcut(cpui::Shortcut::parse("mod-shift-t").unwrap());
    assert_eq!(until_called(&client, &mut harness, "theme use"), ["theme use --usual-fonts -- musicctl"]);
    assert_eq!(background(&harness), usual);
}

#[test]
fn light_or_dark_and_the_accent_are_settings_for_every_theme() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    answer(&client, "theme list", listing(|all| all["look"]["brightness"] = "dark".into()));
    choose_in(&mut harness, "Light or dark", "Dark");
    let lines = until_called(&client, &mut harness, "config set");
    assert_eq!(lines, [r#"config set -- gui.brightness "dark""#]);
    assert!(harness.ctx.theme().is_dark());
    choose_in(&mut harness, "Accent", "Always the same");
    let lines = until_called(&client, &mut harness, "config set");
    assert!(lines[0].starts_with(r##"config set -- gui.accent "#"##), "{lines:?}");
}

/// Chooses `item` in the list `name`.
fn choose_in(harness: &mut Harness<Gui>, name: &str, item: &str) {
    harness.click(Role::ComboBox, name);
    harness.settle();
    harness.click(Role::ListBoxOption, item);
    harness.frame();
}

fn shuffle_slowly(client: &Fake, harness: &mut Harness<Gui>) {
    *client.held.lock().unwrap() = Some("shuffle -- Mix".into());
    harness.app.shared.send(Box::new(|model, ui| model.shared.shuffle_playlist(ui, "Mix")));
    draw_until(harness, "the shuffle", |harness| harness.app.shared.editing);
}

fn press_usual_look(harness: &mut Harness<Gui>) {
    harness.shortcut(cpui::Shortcut::parse("mod-shift-t").unwrap());
    harness.frame();
}

fn was_called(client: &Fake, line: &str) -> bool {
    client.calls.lock().unwrap().iter().any(|call| call == line)
}

#[test]
fn a_change_of_the_themes_does_not_end_another_that_still_runs() {
    let (client, mut harness) = start();
    answer(&client, "theme use", json!({"theme": "musicctl"}));
    shuffle_slowly(&client, &mut harness);
    press_usual_look(&mut harness);
    draw_until(&mut harness, "the usual look", |harness| shows(harness, "The theme is musicctl"));
    assert!(harness.app.shared.editing, "the shuffle still runs");
    harness.advance(crate::state::patience::PATIENCE);
    harness.frame();
    harness.frame();
    harness.click(Role::Button, "Cancel the change");
    wait(&mut harness, idle);
    assert!(shows(&harness, "Cancelled. Nothing was changed."));
}

#[test]
fn the_key_for_the_usual_look_comes_last_when_another_theme_is_on_its_way() {
    let (client, mut harness) = start();
    let usual = background(&harness);
    open_look(&client, &mut harness, listing(|_| {}));
    *client.held.lock().unwrap() = Some("theme use -- Paper".into());
    harness.click(Role::Button, paper());
    draw_until(&mut harness, "Paper", |_| was_called(&client, "theme use -- Paper"));
    press_usual_look(&mut harness);
    assert_eq!(background(&harness), usual, "at once");
    assert!(!was_called(&client, "theme use --usual-fonts -- musicctl"));
    *client.held.lock().unwrap() = None;
    let lines = until_called(&client, &mut harness, "theme use --usual-fonts -- musicctl");
    assert_eq!(lines, ["theme use -- Paper", "theme use --usual-fonts -- musicctl"]);
    assert_eq!(background(&harness), usual);
}

#[test]
fn the_key_for_the_usual_look_works_in_front_of_a_dialog() {
    let (client, mut harness) = start();
    harness.app.shared.send(Box::new(|model, ui| {
        model.shared.prompt(ui, "New playlist", "Name", "", "Create", |_, _, _| {});
    }));
    harness.settle();
    press_usual_look(&mut harness);
    assert_eq!(until_called(&client, &mut harness, "theme use"), ["theme use --usual-fonts -- musicctl"]);
}

#[test]
fn the_themes_are_read_once_after_a_slow_change_and_not_during_it() {
    let (client, mut harness) = start();
    reload(&client, &mut harness, listing(|_| {}));
    shuffle_slowly(&client, &mut harness);
    let before = *client.themes_read.lock().unwrap();
    harness.app.themes.list.reload();
    for _ in 0..50 {
        harness.frame();
        std::thread::sleep(Duration::from_millis(5));
    }
    assert_eq!(*client.themes_read.lock().unwrap(), before);
    *client.held.lock().unwrap() = None;
    draw_until(&mut harness, "the themes", |harness| {
        let list = &harness.app.themes.list;
        !list.is_new() && !list.loading
    });
    harness.settle();
    assert_eq!(*client.themes_read.lock().unwrap(), before + 1);
}

#[test]
fn larger_buttons_do_not_cover_the_seek_bar() {
    let (client, mut harness) = start();
    reload(&client, &mut harness, listing(|all| turn_on(all, "Living room")));
    let (play, bar) =
        (harness.get(Role::Button, "Resume").rect(), harness.get(Role::Slider, "Position").rect());
    let track = bar.y + bar.h / 2.0;
    assert!(play.y + play.h < track, "the button ends at {}, the bar is at {track}", play.y + play.h);
    assert!(play.y >= 760.0 - size::PLAYER_BAR);
}

#[test]
fn the_empty_part_of_the_bars_is_seen_in_every_theme() {
    let all: crate::state::themes::Listing = serde_json::from_str(THEMES).unwrap();
    for (theme, side) in all.themes.iter().flat_map(|theme| Side::BOTH.map(|side| (theme, side))) {
        let (drawn, shelf) = theme.drawn(side);
        let found = crate::colour::contrast(drawn.muted, shelf);
        assert!(found >= 1.09, "{} {side:?}: {found}", theme.name);
    }
}

#[test]
fn cards_far_away_have_their_names_and_are_whole_when_one_comes_to_them() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    harness.resize(1200, 480);
    harness.settle();
    let last = "More about Vesper";
    assert!(harness.find(Role::Button, "Theme Vesper").is_some(), "a screen reader finds it");
    assert!(harness.find(Role::Button, last).is_none(), "nothing more is drawn");
    tab_to(&mut harness, "Theme musicctl");
    harness.key(Key::End);
    harness.settle();
    let bar = harness.get(Role::Button, "Now playing").rect().y;
    assert!(harness.get(Role::Button, last).rect().y < bar);
}

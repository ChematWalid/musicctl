//! The groups of Settings: their order, the search over all of them, and that nothing is out of reach.

use cpui::Key;

use super::features::{answer, until};
use super::settings::{is_open, open_group, options};
use super::*;
use crate::nav::Command;
use crate::state::options::{Kind, Options};

const FIND: &str = "Find a setting";

fn settings(size: (u32, u32), large: f32) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "auth status", json!([{"service": "spotify", "state": "disconnected"}]));
    answer(&client, "phone status", phone::status(json!({})));
    answer(&client, "config show", json!({"mine": {"colour": "blue"}}));
    let place =
        |path: &str| json!({"path": path, "exists": true, "size": 9, "free": 9, "items": 1, "problem": ""});
    let trash = json!({"songs": 2, "size": 99, "same_disk": true});
    let folders =
        json!({"songs": place("/music/Tracks"), "playlists": place("/music/Playlists"), "trash": trash});
    answer(&client, "library show", folders);
    harness.resize(size.0, size.1);
    harness.ctx.set_system_text_scale(large);
    harness.app.page = Page::Settings;
    wait(&mut harness, |gui| gui.shared.options.value.is_some());
    (client, harness)
}

fn known() -> Options {
    serde_json::from_value(options(&[])).unwrap()
}

fn names() -> Vec<String> {
    known().groups.into_iter().map(|group| group.name).collect()
}

fn search(harness: &mut Harness<Gui>, words: &str) {
    harness.click(Role::TextInput, FIND);
    harness.type_text(words);
    harness.settle();
}

fn focused(harness: &Harness<Gui>) -> String {
    harness.focused().and_then(|it| it.name().map(str::to_owned)).unwrap_or_default()
}

#[test]
fn the_groups_are_listed_in_the_order_of_tarab_and_the_first_is_open() {
    let (_, harness) = settings((1200, 760), 1.0);
    let links = harness.all(Role::Link).into_iter();
    let mut rows: Vec<_> = links
        .filter_map(|it| Some((it.rect().y, it.name()?.strip_suffix(" settings")?.to_owned())))
        .collect();
    rows.sort_by(|a, b| a.0.total_cmp(&b.0));
    assert_eq!(rows.into_iter().map(|(_, name)| name).collect::<Vec<_>>(), names());
    assert!(is_open(&harness, &names()[0]));
}

/// What a widget for a setting of this kind is.
fn roles(kind: Kind) -> &'static [Role] {
    match kind {
        Kind::Switch => &[Role::Switch],
        Kind::Choice | Kind::Lines => &[Role::ComboBox, Role::MultilineTextInput],
        Kind::Number => &[Role::SpinButton, Role::CheckBox],
        Kind::Text => &[Role::TextInput],
        Kind::Unknown => &[Role::Label],
    }
}

/// The themes are cards, and what keeps its colours is chosen beside them.
#[test]
fn every_setting_and_part_has_its_place_in_its_group() {
    let (client, mut harness) = settings((1200, 9000), 1.0);
    let on: Vec<_> = known().settings.into_iter().filter(|it| it.key.ends_with(".enabled")).collect();
    let mut all = options(&[("recommend.daily_after", json!("delete"))]);
    for row in all["settings"].as_array_mut().unwrap() {
        if on.iter().any(|it| it.key == row["key"]) {
            row["value"] = true.into();
        }
    }
    answer(&client, "config options", all.clone());
    harness.app.shared.options.reload();
    wait(&mut harness, |gui| !gui.shared.options.loading && !gui.shared.options.is_new());
    let known: Options = serde_json::from_value(all).unwrap();
    let mut left = Vec::new();
    for group in &known.groups {
        open_group(&mut harness, &group.name);
        if group.name == "Appearance" {
            harness.click(Role::Button, "Fonts: the usual ones");
            harness.settle();
        }
        for item in group.sections.iter().flat_map(|section| &section.items) {
            let Some(setting) = known.get(item) else { continue };
            assert!(known.wanted(item).is_some(), "{item}");
            let named = |role: &Role| harness.all(*role).iter().any(|it| it.name() == Some(&setting.label));
            let own = setting.kind == Kind::Number && setting.value.is_null();
            let own = own && harness.find(Role::CheckBox, "Choose it yourself").is_some();
            if !roles(setting.kind).iter().any(named) && !own {
                left.push(item.clone());
            }
        }
    }
    assert_eq!(left, ["gui.theme", "gui.keep_colours"]);
    for (group, words) in [
        ("Appearance", "New theme"),
        ("Library", "Move…"),
        ("Library", "Empty the trash…"),
        ("Library", "Run the setup again"),
        ("Accounts", "Log in to Spotify"),
        ("Accounts", "Keys and passwords"),
        ("Phone", "New password"),
        ("Phone", "Tempus for Android"),
        ("Plugins", "Other values in the config file"),
    ] {
        open_group(&mut harness, group);
        until(&mut harness, words);
    }
    for (group, switch) in [
        ("Playback", "Count what I listen to"),
        ("Recommendations", "Make a new playlist each day"),
        ("Phone", "Play on the phone what is on this computer"),
    ] {
        open_group(&mut harness, group);
        assert!(harness.find(Role::Switch, switch).is_some(), "{switch}");
    }
    open_group(&mut harness, "Playback");
    assert!(harness.find(Role::ComboBox, "When the GUI closes").is_some());
}

#[test]
fn a_search_leads_to_the_setting_with_the_keyboard_alone() {
    let (_, mut harness) = settings((1200, 760), 1.0);
    search(&mut harness, "xqzt");
    assert!(shows(&harness, "No setting is found by"));
    harness.key(Key::Escape);
    harness.settle();
    assert_eq!((harness.app.model.settings.shown.words.as_str(), focused(&harness).as_str()), ("", FIND));
    harness.type_text("numbers");
    harness.settle();
    picture(&harness, "settings-found");
    harness.key(Key::Down);
    harness.settle();
    let label = "Number the songs in these folders";
    while focused(&harness) != label {
        harness.key(Key::Tab);
        assert_ne!(focused(&harness), FIND, "the results are left");
    }
    harness.key(Key::Enter);
    harness.settle();
    assert!(is_open(&harness, "Players and devices"));
    assert_eq!(focused(&harness), label);
    picture(&harness, "settings-sought");
    let place = harness.get(Role::Switch, label).rect();
    assert!((0.0..660.0).contains(&place.y), "{place:?}");
    harness.key(Key::Tab);
    assert_eq!(harness.focused().map(|it| it.node.role()), Some(Role::Switch), "Tab goes on from there");
}

#[test]
fn whatever_something_leads_to_has_the_keyboard_and_is_in_sight() {
    let (_, mut harness) = settings((1200, 760), 1.0);
    let known = known();
    let mut left = Vec::new();
    for item in known.groups.iter().flat_map(|group| &group.sections).flat_map(|section| &section.items) {
        let part = known.parts.iter().find(|part| part.name == *item).map(|part| &part.label);
        let Some(label) = known.wanted(item).map(|setting| &setting.label).or(part) else { continue };
        harness.app.model.show_setting(item);
        harness.settle();
        let place = harness.focused().map(|it| (it.node.role(), it.rect().y));
        let is_there = matches!(place, Some((Role::Group, y)) if (0.0..660.0).contains(&y));
        if focused(&harness) != *label || !is_there {
            left.push((item, focused(&harness), place));
        }
    }
    assert!(left.is_empty(), "{left:?}");
}

#[test]
fn what_is_searched_while_a_theme_is_changed_has_the_keyboard_too() {
    let (_, mut harness) = settings((1200, 760), 1.0);
    open_group(&mut harness, "Appearance");
    harness.click(Role::Button, "New theme");
    harness.settle();
    harness.app.model.show_setting("gui.accent");
    harness.settle();
    assert!(harness.app.model.themes.editing);
    assert_eq!(focused(&harness), "Accent");
}

#[test]
fn enter_in_the_field_shows_the_best_one() {
    let (_, mut harness) = settings((1200, 760), 1.0);
    search(&mut harness, "audio format");
    harness.key(Key::Enter);
    harness.settle();
    assert!(is_open(&harness, "Downloads"));
}

#[test]
fn choosing_a_group_ends_the_search() {
    let (_, mut harness) = settings((1200, 760), 1.0);
    for group in ["Sync", "Sync", "Appearance"] {
        search(&mut harness, "folder");
        open_group(&mut harness, group);
        assert_eq!(harness.get(Role::TextInput, FIND).node.value().unwrap_or_default(), "", "{group}");
    }
}

#[test]
fn the_arrows_go_from_group_to_group_and_tab_into_the_open_one() {
    let (_, mut harness) = settings((1200, 760), 1.0);
    let names = names();
    open_group(&mut harness, &names[0]);
    for name in &names[1..] {
        harness.key(Key::Down);
        harness.settle();
        assert!(is_open(&harness, name) && focused(&harness) == format!("{name} settings"), "{name}");
    }
    harness.key(Key::Down);
    harness.settle();
    assert!(is_open(&harness, names.last().unwrap()), "it ends there");
    harness.key(Key::Tab);
    assert_eq!(focused(&harness), "Use plugins");
    harness.click(Role::Link, "Plugins settings");
    harness.key(Key::Home);
    harness.settle();
    assert!(is_open(&harness, &names[0]));
}

#[test]
fn a_small_window_with_large_text_has_a_choice_instead_of_the_list() {
    let (_, mut harness) = settings((900, 480), 2.0);
    assert!(harness.find(Role::Link, "Sync settings").is_none());
    harness.click(Role::ComboBox, "Group of settings");
    harness.settle();
    harness.click(Role::ListBoxOption, "Playback");
    harness.settle();
    assert!(is_open(&harness, "Playback"));
    search(&mut harness, "folder");
    let choice = harness.get(Role::ComboBox, "Group of settings");
    assert_eq!(choice.node.value(), Some("All groups"), "a search is in all of them");
}

#[test]
fn what_leads_here_opens_its_group_and_back_leads_away_again() {
    for (command, group) in
        [(Command::Days, "Recommendations"), (Command::Accounts, "Accounts"), (Command::Folders, "Library")]
    {
        let (_, mut harness) = settings((1200, 760), 1.0);
        harness.app.page = Page::Discover;
        harness.settle();
        harness.app.shared.send(Box::new(move |_, ui| ui.trigger(command)));
        draw_until(&mut harness, group, |harness| is_open(harness, group));
        harness.settle();
        harness.shortcut(cpui::Shortcut::parse("alt-left").unwrap());
        harness.settle();
        assert_eq!(harness.app.page, Page::Discover, "{group}");
    }
}

#[test]
fn every_group_fits_and_can_be_looked_at() {
    for (name, size, large) in [
        ("usual", (1200, 760), 1.0),
        ("small", (900, 480), 1.0),
        ("large", (1200, 760), 1.6),
        ("least", (900, 480), 2.0),
        ("whole", (1200, 1700), 1.0),
    ] {
        let (_, mut harness) = settings(size, large);
        for dark in [false, true] {
            harness.ctx.set_system_dark(dark);
            harness.ctx.set_theme(if dark {
                theme::dark(Tint::default())
            } else {
                theme::light(Tint::default())
            });
            for group in names() {
                harness.app.model.settings.shown.group.clone_from(&group);
                harness.settle();
                harness.frame();
                harness.settle();
                assert!(is_open(&harness, &group));
                for role in [Role::Switch, Role::Button, Role::ComboBox, Role::TextInput] {
                    for it in harness.all(role) {
                        let right = it.rect().right();
                        assert!(right <= size.0 as f32, "{group}, {name}: {:?} ends at {right}", it.name());
                    }
                }
                picture(&harness, &format!("groups-{name}-{}-{group}", if dark { "dark" } else { "light" }));
            }
        }
    }
}

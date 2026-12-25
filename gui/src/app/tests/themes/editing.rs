//! The editor: the GUI itself shows the draft.

use super::*;

/// The editor with a copy of `name`, or with that theme if `own`.
fn open_editor(client: &Fake, harness: &mut Harness<Gui>, all: Value, name: &str, item: &str) {
    checked(client, json!([]), json!({}), true);
    open_look(client, harness, all);
    harness.click(Role::Button, &format!("More about {name}"));
    harness.settle();
    harness.click(Role::MenuItem, item);
    harness.settle();
    until(harness, "Shape");
    harness.settle();
}

/// What `theme check` answers.
fn checked(client: &Fake, unreadable: Value, corrected: Value, free: bool) {
    let theme = json!({"unreadable": unreadable, "corrected": corrected});
    answer(client, "theme check", json!({"theme": theme, "name": "Paper 2", "free": free}));
}

fn corners(harness: &mut Harness<Gui>) -> f32 {
    harness.click(Role::Slider, "Roundness of corners");
    harness.settle();
    harness.key(Key::End);
    harness.settle();
    harness.ctx.theme().radius
}

#[test]
fn changes_are_seen_at_once_and_closing_brings_back_the_theme_from_before() {
    let (client, mut harness) = start();
    let usual = *harness.ctx.theme();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    assert_ne!(harness.ctx.theme().background, usual.background, "the copy is seen");
    let radius = harness.ctx.theme().radius;
    assert!(corners(&mut harness) > radius);
    picture(&harness, "themes-editor");
    harness.app.page = Page::Tracks;
    harness.settle();
    assert_ne!(harness.ctx.theme().background, usual.background, "on every page");
    harness.app.page = Page::Settings;
    harness.settle();
    harness.click(Role::Button, "Close");
    harness.settle();
    assert_eq!(*harness.ctx.theme(), usual);
    assert!(calls(&client).is_empty(), "nothing was saved");

    assert!(shows(&harness, "Your theme “Paper 2” is not saved yet."));
    harness.click(Role::Button, "Go on with your theme");
    harness.settle();
    assert_ne!(harness.ctx.theme().background, usual.background);
}

#[test]
fn a_draft_is_kept_with_the_window() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    corners(&mut harness);
    let state = serde_json::to_string(&harness.app.window.state).unwrap();
    let state: crate::state::window::WindowState = serde_json::from_str(&state).unwrap();
    assert_eq!(state.theme_draft.unwrap().values["corners"], 16);
}

#[test]
fn a_copy_is_saved_under_its_name_and_turned_on() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    corners(&mut harness);
    answer(&client, "theme save", json!({"theme": "Paper 2"}));
    harness.click(Role::Button, "Save");
    let lines = until_called(&client, &mut harness, "theme save");
    assert_eq!(lines, ["theme save --use --correct-colours --from=Paper --set=corners=16 -- Paper 2"]);
    until(&mut harness, "Saved the theme Paper 2");
    assert!(harness.app.window.state.theme_draft.is_none() && !harness.app.themes.editing);
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo"), ["undo --theme"]);
}

#[test]
fn an_own_theme_is_changed_only_if_its_file_is_still_the_same() {
    let (client, mut harness) = start();
    let all = mine(&[], json!([]), json!({}));
    open_editor(&client, &mut harness, all, "Mine", "Change");
    let save = |harness: &Harness<Gui>| harness.get(Role::Button, "Save").node.is_disabled();
    assert!(save(&harness), "nothing was changed");
    corners(&mut harness);
    let why = "Mine was changed by something else since you opened it.";
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "UsageError", "message": why, "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("theme save".into(), refused));
    harness.click(Role::Button, "Save");
    let lines = until_called(&client, &mut harness, "theme save");
    assert_eq!(lines, ["theme save --use --correct-colours --was=s1 --set=corners=16 -- Mine"]);
    until(&mut harness, why);
    assert!(harness.app.themes.editing, "the draft is still there");

    harness.click(Role::Button, "Save as…");
    harness.settle();
    answer(&client, "theme save", json!({"theme": "Mine 2"}));
    harness.click(Role::Button, "Save");
    let lines = until_called(&client, &mut harness, "theme save");
    assert_eq!(lines, ["theme save --use --correct-colours --from=Mine --set=corners=16 -- Mine 2"]);
}

#[test]
fn a_name_that_exists_is_told_while_typing() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    checked(&client, json!([]), json!({}), false);
    harness.click(Role::TextInput, "Name of the theme");
    harness.type_text("x");
    draw_until(&mut harness, "taken", |harness| harness.app.themes.checked.taken);
    harness.settle();
    assert!(harness.get(Role::Button, "Save").node.is_disabled());
    assert!(shows(&harness, "There is a theme of that name already"));
    assert!(
        shows(&harness, "It will be called “Paper 2”."),
        "a name that no file can have is changed, and shown"
    );
}

/// The table alone decides what there is.
#[test]
fn every_field_of_the_table_is_in_the_editor_and_a_new_one_too() {
    let (client, mut harness) = start();
    let all = listing(|all| {
        let new = json!({"name": "sparkle", "kind": "number", "group": "Glitter", "label": "Sparkle", "help": "",
                         "min": 0, "max": 9, "more": false, "keys": ["sparkle"], "choices": []});
        all["fields"].as_array_mut().unwrap().push(new);
        all["themes"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .for_each(|theme| theme["values"]["sparkle"] = 3.into());
    });
    open_editor(&client, &mut harness, all.clone(), "Paper", "Copy and change");
    harness.resize(1200, 3000);
    harness.click(Role::Button, "More colours");
    harness.settle();
    harness.settle();
    picture(&harness, "themes-editor-all");
    for field in all["fields"].as_array().unwrap() {
        let label = field["label"].as_str().unwrap();
        let named =
            |role| harness.all(role).into_iter().any(|it| it.name().is_some_and(|it| it.starts_with(label)));
        let role = match field["kind"].as_str().unwrap() {
            "colour" => Role::ComboBox,
            "number" => Role::Slider,
            _ => Role::ComboBox,
        };
        assert!(named(role), "{label}");
    }
    harness.click(Role::Slider, "Sparkle");
    harness.key(Key::End);
    harness.settle();
    assert_eq!(harness.app.window.state.theme_draft.as_ref().unwrap().options(), ["--set=sparkle=9"]);
}

#[test]
fn a_field_goes_back_and_the_other_side_is_a_click_away() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    corners(&mut harness);
    harness.click(Role::Button, "Roundness of corners: as in the theme it was copied from");
    harness.settle();
    assert!(!harness.app.window.state.theme_draft.as_ref().unwrap().is_changed());
    assert!(!harness.ctx.theme().is_dark());
    harness.click(Role::RadioButton, "Dark");
    harness.settle();
    assert!(harness.ctx.theme().is_dark());
}

#[test]
fn a_colour_is_typed_and_the_warning_is_beside_it() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    checked(&client, unreadable("#aaaaaa", "#eeeeee"), json!({"light.quiet_text": "#555555"}), true);
    harness.click(Role::ComboBox, "Quiet text");
    harness.settle();
    let typed = harness.all(Role::TextInput).pop().unwrap().center();
    harness.click_at(typed);
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("#aaaaaa");
    harness.key(Key::Enter);
    harness.settle();
    let draft = harness.app.window.state.theme_draft.as_ref().unwrap();
    assert_eq!(draft.values["light.quiet_text"], "#aaaaaa");
    harness.key(Key::Escape);
    draw_until(&mut harness, "checked", |harness| !harness.app.themes.checked.unreadable.is_empty());
    harness.settle();
    until(&mut harness, "Drawn as #555555, as yours would be hard to see");
    assert_eq!(written(harness.ctx.theme().muted_foreground), "#555555", "as it will be");
    picture(&harness, "themes-editor-warning");
    harness.click(Role::CheckBox, "Keep my colours, also where they are hard to see");
    harness.settle();
    assert_eq!(written(harness.ctx.theme().muted_foreground), "#aaaaaa");
    assert!(shows(&harness, "Quiet text on the sidebar is hard to read"));
    answer(&client, "theme save", json!({"theme": "Paper 2"}));
    harness.click(Role::Button, "Save");
    let lines = until_called(&client, &mut harness, "theme save");
    let set = "--from=Paper --set=light.quiet_text=#aaaaaa -- Paper 2";
    assert_eq!(lines, [format!("theme save --use --keep-colours {set}")]);
}

#[test]
fn a_theme_is_made_with_the_keyboard_alone() {
    let (client, mut harness) = start();
    checked(&client, json!([]), json!({}), true);
    open_look(&client, &mut harness, listing(|_| {}));
    harness.click(Role::Button, "Theme Paper");
    until_called(&client, &mut harness, "theme use");
    tab_to(&mut harness, "More about Paper");
    harness.key(Key::Enter);
    harness.settle();
    while harness.focused().is_none_or(|it| it.name() != Some("Copy and change")) {
        harness.key(Key::Down);
        harness.settle();
    }
    harness.key(Key::Enter);
    until(&mut harness, "Shape");
    tab_to(&mut harness, "Roundness of corners");
    harness.key(Key::End);
    harness.settle();
    tab_to(&mut harness, "Save");
    answer(&client, "theme save", json!({"theme": "Paper 2"}));
    harness.key(Key::Enter);
    let lines = until_called(&client, &mut harness, "theme save");
    assert_eq!(lines, ["theme save --use --correct-colours --from=Paper --set=corners=16 -- Paper 2"]);
}

#[test]
fn another_draft_is_not_forgotten_without_a_question() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    corners(&mut harness);
    harness.click(Role::Button, "Close");
    harness.settle();
    harness.click(Role::Button, "More about Studio");
    harness.settle();
    harness.click(Role::MenuItem, "Copy and change");
    harness.settle();
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert_eq!(harness.app.window.state.theme_draft.as_ref().unwrap().base, "Paper");
}

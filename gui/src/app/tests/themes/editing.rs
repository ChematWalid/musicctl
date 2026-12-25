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
    let card = |harness: &Harness<Gui>| harness.focused().and_then(|it| it.name().map(str::to_owned));
    assert_eq!(card(&harness).as_deref(), Some(paper()), "where the editor was opened");
    harness.click(Role::Button, "Go on with your theme");
    harness.settle();
    assert_eq!(card(&harness).as_deref(), Some("Name of the theme"));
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
    let is_of_page = |name: &str| name.ends_with("as a number") || name == "Name of the theme";
    let fields = harness.all(Role::TextInput).into_iter();
    let typed = fields.filter(|it| !it.name().is_some_and(is_of_page)).next_back().unwrap().center();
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

fn draft(harness: &Harness<Gui>) -> &crate::state::themes::Draft {
    harness.app.window.state.theme_draft.as_ref().unwrap()
}

#[test]
fn a_draft_of_a_theme_that_is_gone_is_saved_whole() {
    let (client, mut harness) = start();
    let all = mine(&[("text_size", 17.into())], json!([]), json!({}));
    open_editor(&client, &mut harness, all, "Mine", "Change");
    corners(&mut harness);
    harness.click(Role::Button, "Close");
    harness.settle();
    reload(&client, &mut harness, listing(|_| {}));
    harness.click(Role::Button, "Go on with your theme");
    harness.settle();
    answer(&client, "theme save", json!({"theme": "Mine"}));
    harness.click(Role::Button, "Save");
    let lines = until_called(&client, &mut harness, "theme save");
    assert!(lines[0].starts_with("theme save --use --correct-colours --from=musicctl --set="), "{lines:?}");
    for part in ["--set=corners=16", "--set=text_size=17", "--set=light.background=#", "-- Mine"] {
        assert!(lines[0].contains(part), "{part}: {lines:?}");
    }
}

#[test]
fn a_typed_name_and_the_choice_about_colours_are_work_too() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    harness.click(Role::TextInput, "Name of the theme");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("My evening");
    harness.settle();
    harness.click(Role::Button, "Close");
    harness.settle();
    assert_eq!(draft(&harness).name, "My evening");
    let mut kept = draft(&harness).clone();
    (kept.name, kept.keep) = (kept.named.clone(), !kept.kept);
    assert!(kept.is_changed());
}

#[test]
fn what_is_changed_while_it_is_saved_is_not_lost() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    corners(&mut harness);
    answer(&client, "theme save", json!({"theme": "Paper 2", "stamp": "s2"}));
    let line = "theme save --use --correct-colours --from=Paper --set=corners=16 -- Paper 2";
    *client.held.lock().unwrap() = Some(line.into());
    harness.click(Role::Button, "Save");
    draw_until(&mut harness, "saving", |harness| harness.app.shared.editing);
    harness.click(Role::Slider, "Size of text");
    harness.key(Key::End);
    harness.settle();
    *client.held.lock().unwrap() = None;
    until(&mut harness, "Saved the theme Paper 2");
    assert!(harness.app.themes.editing && draft(&harness).own);
    assert_eq!(draft(&harness).options(), ["--set=text_size=18"]);
    assert_eq!((draft(&harness).base.as_str(), draft(&harness).stamp.as_str()), ("Paper 2", "s2"));
}

#[test]
fn a_draft_is_thrown_away_only_after_a_question() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    corners(&mut harness);
    harness.click(Role::Button, "Close");
    harness.settle();
    harness.click(Role::Button, "Throw it away");
    harness.settle();
    assert!(harness.app.window.state.theme_draft.is_some());
    assert!(shows(&harness, "It is not saved, and this cannot be undone."));
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert!(harness.app.window.state.theme_draft.is_some());
}

#[test]
fn the_key_for_undo_is_for_the_fields_and_never_for_a_playlist() {
    let (client, mut harness) = start();
    harness.app.shared.send(Box::new(|model, ui| model.shared.shuffle_playlist(ui, "Mix")));
    until_called(&client, &mut harness, "shuffle");
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    let radius = harness.ctx.theme().radius;
    corners(&mut harness);
    calls(&client);
    for _ in 0..3 {
        harness.shortcut(cpui::Shortcut::command('z'));
        harness.settle();
    }
    assert_eq!(harness.ctx.theme().radius, radius);
    assert!(!draft(&harness).is_changed());
    assert!(calls(&client).iter().all(|line| line.starts_with("theme ")), "no playlist was changed");
}

#[test]
fn a_theme_with_one_side_has_a_button_for_the_other() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Black", "Copy and change");
    assert!(harness.find(Role::RadioButton, "Light").is_none() && harness.ctx.theme().is_dark());
    harness.click(Role::Button, "Add a light side");
    harness.settle();
    assert!(!harness.ctx.theme().is_dark());
    assert!(harness.find(Role::RadioButton, "Light").is_some());
    assert_eq!(draft(&harness).options(), ["--set=sides=both"]);
}

#[test]
fn a_check_that_failed_is_told_and_the_last_answer_stays() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    checked(&client, unreadable("#aaaaaa", "#eeeeee"), json!({}), false);
    corners(&mut harness);
    draw_until(&mut harness, "checked", |harness| harness.app.themes.checked.taken);
    let why = "The library is locked";
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "LockError", "message": why, "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("theme check".into(), refused));
    harness.key(Key::Home);
    until(&mut harness, why);
    let found = &harness.app.themes.checked;
    assert!(found.taken && !found.unreadable.is_empty());
}

#[test]
fn a_number_is_typed_and_one_out_of_range_changes_nothing() {
    let (client, mut harness) = start();
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    harness.click(Role::TextInput, "Size of text as a number");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("17");
    harness.settle();
    harness.type_text("0");
    harness.settle();
    assert_eq!(draft(&harness).values["text_size"], 17, "170 is too much");
    assert!(harness.find(Role::Button, "Increase").is_none(), "nothing without a name of its own");
}

#[test]
fn a_small_window_shows_the_head_colours_and_cards_without_scrolling() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    harness.resize(900, 480);
    harness.settle();
    picture(&harness, "themes-small");
    let bar = harness.get(Role::Button, "Now playing").rect().y;
    let card = harness.get(Role::Button, "Theme musicctl").rect();
    assert!(card.y + size::THEME_PREVIEW / 2.0 < bar, "{card:?}, the bar is at {bar}");
    open_editor(&client, &mut harness, listing(|_| {}), "Paper", "Copy and change");
    harness.resize(900, 480);
    harness.settle();
    picture(&harness, "themes-editor-small");
    assert!(harness.get(Role::ComboBox, "Page").rect().bottom() < bar);
    let save = harness.get(Role::Button, "Save").rect();
    harness.scroll_at(harness.get(Role::ComboBox, "Page").center(), 0.0, 2000.0);
    harness.settle();
    assert_eq!(harness.get(Role::Button, "Save").rect(), save, "it stays");
}

//! What the menu of a theme does with its file, and themes from somewhere else.

use super::*;

fn menu_of(harness: &mut Harness<Gui>, name: &str) -> Vec<String> {
    harness.click(Role::Button, &format!("More about {name}"));
    harness.settle();
    harness.all(Role::MenuItem).iter().filter_map(|it| it.name().map(str::to_owned)).collect()
}

#[test]
fn a_ready_made_theme_can_only_be_copied_and_exported() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, mine(&[], json!([]), json!({})));
    assert_eq!(menu_of(&mut harness, "Paper"), ["Use", "Use one side", "Copy and change", "Export…"]);
    harness.key(Key::Escape);
    harness.settle();
    let own = ["Use", "Use one side", "Change", "Copy and change", "Rename…", "Export…", "Delete"];
    assert_eq!(menu_of(&mut harness, "Mine"), own);
}

#[test]
fn an_own_theme_is_renamed_and_deleted_with_undo() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, mine(&[], json!([]), json!({})));
    menu_of(&mut harness, "Mine");
    harness.click(Role::MenuItem, "Rename…");
    harness.settle();
    harness.type_text("Night");
    harness.key(Key::Enter);
    let lines = until_called(&client, &mut harness, "theme rename");
    assert!(lines[0].starts_with("theme rename -- Mine ") && lines[0].contains("Night"), "{lines:?}");

    menu_of(&mut harness, "Mine");
    harness.click(Role::MenuItem, "Delete");
    assert_eq!(until_called(&client, &mut harness, "theme delete"), ["theme delete -- Mine"], "no question");
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo"), ["undo --theme"]);
}

#[test]
fn an_import_asks_for_a_name_if_there_is_one_and_says_what_it_left_out() {
    let (client, mut harness) = start();
    open_look(&client, &mut harness, listing(|_| {}));
    let taken = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "NameTakenError", "message": "There is a theme of that name", "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("theme import".into(), taken));
    harness.app.shared.send(Box::new(|model, ui| {
        model.add_files(ui, vec!["/tmp/Night.toml".into()]);
    }));
    until_called(&client, &mut harness, "theme import");
    until(&mut harness, "There is a theme of that name already");
    answer(&client, "theme import", json!({"theme": "Night 2", "left_out": ["glitter"], "about": ""}));
    harness.type_text(" 2");
    harness.key(Key::Enter);
    let lines = until_called(&client, &mut harness, "theme import");
    assert!(
        lines[0].starts_with("theme import --name=") && lines[0].ends_with("-- /tmp/Night.toml"),
        "{lines:?}"
    );
    until(&mut harness, "Imported the theme Night 2. It is not on yet.");
    until(&mut harness, "glitter");
}

#[test]
fn a_theme_that_is_dropped_on_the_gui_is_imported_and_songs_are_not() {
    let (client, mut harness) = start();
    harness.app.shared.send(Box::new(|model, ui| {
        model.add_files(ui, vec!["/tmp/Night.TOML".into(), "/tmp/Song.mp3".into()]);
    }));
    until(&mut harness, "Copy 1 file into your library?");
    harness.click(Role::Button, "Cancel");
    assert_eq!(until_called(&client, &mut harness, "theme import"), ["theme import -- /tmp/Night.TOML"]);
}

fn drop_two(harness: &mut Harness<Gui>) {
    harness.app.shared.send(Box::new(|model, ui| {
        model.add_files(ui, vec!["/tmp/Night.toml".into(), "/tmp/Day.toml".into()]);
    }));
}

fn refuse(client: &Fake, line: &str, kind: &str, why: &str) {
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": kind, "message": why, "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, (line.into(), refused));
}

fn typed(harness: &Harness<Gui>) -> Option<&str> {
    harness.app.shared.questions.prompt.as_ref().map(|asked| asked.value.as_str())
}

#[test]
fn two_dropped_themes_with_taken_names_are_asked_for_one_after_the_other() {
    let (client, mut harness) = start();
    for name in ["Night", "Day"] {
        refuse(&client, &format!("theme import -- /tmp/{name}.toml"), "NameTakenError", "taken");
        answer(&client, &format!("theme import --name={name} 2"), json!({"theme": format!("{name} 2")}));
    }
    drop_two(&mut harness);
    for name in ["Night", "Day"] {
        draw_until(&mut harness, name, |harness| typed(harness) == Some(name));
        harness.settle();
        harness.key(Key::End);
        harness.type_text(" 2");
        harness.key(Key::Enter);
        until_called(&client, &mut harness, &format!("theme import --name={name} 2 -- /tmp/{name}.toml"));
    }
    until(&mut harness, "Imported the themes Night 2 and Day 2. None is on yet.");
    assert!(shows(&harness, "Undo takes back only the last one, Day 2."));
    picture(&harness, "themes-two-imported");
}

#[test]
fn dropped_themes_wait_while_somebody_types_in_a_dialog() {
    let (client, mut harness) = start();
    refuse(&client, "theme import", "NameTakenError", "taken");
    harness.app.shared.send(Box::new(|model, ui| {
        model.shared.prompt(ui, "New playlist", "Name", "", "Create", |_, _, _| {});
    }));
    harness.settle();
    harness.type_text("Songs for the long drive");
    drop_two(&mut harness);
    harness.settle();
    assert_eq!(typed(&harness), Some("Songs for the long drive"));
    assert!(!calls(&client).iter().any(|call| call.starts_with("theme import")));
    harness.key(Key::Escape);
    draw_until(&mut harness, "the first theme", |harness| typed(harness) == Some("Night"));
    harness.settle();
    harness.key(Key::Escape);
    draw_until(&mut harness, "the second theme", |harness| typed(harness) == Some("Day"));
}

#[test]
fn every_dropped_file_that_is_no_theme_is_named() {
    let (client, mut harness) = start();
    for name in ["Night", "Day"] {
        let line = format!("theme import -- /tmp/{name}.toml");
        refuse(&client, &line, "UsageError", &format!("{name}.toml is no theme"));
    }
    drop_two(&mut harness);
    until(&mut harness, "That did not work");
    assert!(shows(&harness, "Night.toml is no theme") && shows(&harness, "Day.toml is no theme"));
}

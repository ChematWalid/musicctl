//! What the menu of a theme does with its file, and themes from somewhere else.

use std::path::Path;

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
        model.shared.import_theme(ui, Path::new("/tmp/Night.toml"), None);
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
    assert_eq!(until_called(&client, &mut harness, "theme import"), ["theme import -- /tmp/Night.TOML"]);
    assert!(shows(&harness, "Copy 1 file into your library?"));
}

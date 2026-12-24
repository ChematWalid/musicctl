//! Playlists that are new, renamed or gone, in every field and list.

use super::features::{answer, until, until_called};
use super::*;

const SMART: &str = "Its rule fills this playlist";

fn playlists(client: &Fake, names: &[&str]) {
    let rows: Vec<_> = names.iter().map(|name| json!({"name": name, "tracks": 1})).collect();
    client.answers.lock().unwrap().push(("list".into(), json!({"ok": true, "data": rows, "meta": {}})));
}

/// The form "Add a song" with a song in it.
fn form(setup: Setup) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start_with(setup);
    harness.click(Role::Link, "Discover");
    harness.click(Role::Tab, "Add a song");
    harness.settle();
    harness.click(Role::TextInput, "Song");
    harness.type_text("Mira - Bahr");
    harness.settle();
    calls(&client);
    (client, harness)
}

fn type_playlist(harness: &mut Harness<Gui>, name: &str) {
    harness.click(Role::ComboBox, "Playlist");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text(name);
    harness.settle();
}

fn field(harness: &Harness<Gui>, name: &str) -> Option<String> {
    harness.get(Role::ComboBox, name).node.value().map(str::to_owned)
}

fn is_off(harness: &Harness<Gui>, button: &str) -> bool {
    harness.get(Role::Button, button).node.is_disabled()
}

#[test]
fn a_new_name_is_chosen_with_enter_and_the_song_lands_there() {
    for (setup, (width, height), look) in [
        (Setup::new(), (1200, 760), "light"),
        (Setup::new().theme(theme::dark(Tint::default())), (900, 480), "dark"),
    ] {
        let (client, mut harness) = form(setup);
        harness.resize(width, height);
        harness.settle();
        type_playlist(&mut harness, "Road/trip");
        assert!(harness.find(Role::ListBoxOption, "Create “Road/trip”").is_some());
        picture(&harness, &format!("new-playlist-typed-{look}"));
        harness.key(cpui::Key::Enter);
        harness.settle();
        assert_eq!(field(&harness, "Playlist").as_deref(), Some("Road/trip (new)"));
        picture(&harness, &format!("new-playlist-chosen-{look}"));

        playlists(&client, &["Mix", "Other", "Road_trip"]);
        let results = json!([{"playlist": "Road_trip", "status": "added", "position": 1}]);
        answer(&client, "add", json!({"track": "Bahr.mp3", "results": results}));
        harness.click(Role::Button, "Add");
        let asked = until_called(&client, &mut harness, "add");
        assert_eq!(asked, ["add --playlist=Road/trip -- Mira - Bahr"]);
        until(&mut harness, "Added Mira - Bahr to Road_trip");
        wait(&mut harness, idle);
        assert!(harness.app.shared.has(&Source::Playlist("Road_trip".into())), "without being told of it");
        assert_eq!(field(&harness, "Playlist").as_deref(), Some("Road_trip"), "as musicctl calls it");
        picture(&harness, &format!("new-playlist-added-{look}"));
        harness.click(Role::Button, "Open");
        wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Road_trip".into()));
    }
}

#[test]
fn a_click_creates_it_too_and_another_one_can_be_chosen_after() {
    let (client, mut harness) = form(Setup::new());
    type_playlist(&mut harness, "Gym");
    harness.click(Role::ListBoxOption, "Create “Gym”");
    harness.settle();
    assert_eq!(field(&harness, "Playlist").as_deref(), Some("Gym (new)"));
    type_playlist(&mut harness, "oth");
    harness.key(cpui::Key::Enter);
    harness.settle();
    assert_eq!(field(&harness, "Playlist").as_deref(), Some("Other"));
    harness.click(Role::Button, "Add");
    assert_eq!(until_called(&client, &mut harness, "add"), ["add --playlist=Other -- Mira - Bahr"]);
}

#[test]
fn what_cannot_be_the_target_is_refused_with_the_reason() {
    let (client, mut harness) = form(Setup::new());
    let rows = json!([{"name": "Mix", "tracks": 3}, {"name": "Rap", "tracks": 3, "kind": "smart"}]);
    client.answers.lock().unwrap().push(("list".into(), json!({"ok": true, "data": rows, "meta": {}})));
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.has(&Source::Playlist("Rap".into())));
    let long = "a".repeat(201);
    for (name, why) in [("rap", SMART), ("...", "needs a letter or a number"), (&long, "too long")] {
        type_playlist(&mut harness, name);
        harness.key(cpui::Key::Enter);
        harness.settle();
        assert!(shows(&harness, why), "{name}");
        assert!(is_off(&harness, "Add"), "{name}");
    }
    picture(&harness, "new-playlist-refused");
    type_playlist(&mut harness, "Mix");
    harness.key(cpui::Key::Enter);
    harness.settle();
    assert!(!is_off(&harness, "Add") && !shows(&harness, "too long"));
}

#[test]
fn the_first_playlist_of_all_is_typed_as_plain_text() {
    let (client, mut harness) = form(Setup::new());
    playlists(&client, &[]);
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().is_empty());
    harness.click(Role::TextInput, "Playlist");
    harness.type_text("First");
    harness.key(cpui::Key::Enter);
    assert_eq!(until_called(&client, &mut harness, "add"), ["add --playlist=First -- Mira - Bahr"]);
}

#[test]
fn a_field_to_read_from_says_that_nothing_has_the_name() {
    let (_, mut harness) = start();
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Tab, "Push and pull");
    harness.settle();
    harness.click(Role::ComboBox, "Playlists to push");
    harness.type_text("Gym");
    harness.settle();
    assert!(harness.find(Role::ListBoxOption, "Create “Gym”").is_none());
    assert!(shows(&harness, "Nothing here has this name"));
}

/// It would be pushed without being seen.
#[test]
fn a_chosen_playlist_that_is_gone_is_still_seen() {
    let (client, mut harness) = start();
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Tab, "Push and pull");
    harness.settle();
    harness.click(Role::ComboBox, "Playlists to push");
    harness.settle();
    harness.click(Role::ListBoxOption, "Other");
    harness.key(cpui::Key::Escape);
    playlists(&client, &["Mix"]);
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().len() == 1);
    let chosen = harness.all(Role::Button);
    assert!(chosen.iter().any(|it| it.node.description().is_some_and(|name| name == "Other (gone)")));
}

/// Else the song would make a new playlist of the old name.
#[test]
fn a_song_that_waits_for_a_choice_follows_its_playlist_to_the_new_name() {
    let (client, mut harness) = start();
    let song = json!({"song": "Mira - Bahr", "playlist": "Mix",
                      "choices": [{"title": "Bahr", "url": "https://x/y"}]});
    harness.app.shared.refusals.list = vec![serde_json::from_value(song).unwrap()];
    playlists(&client, &["Other", "Party"]);
    answer(&client, "playlist rename", json!({"playlist": "Party"}));
    harness.app.shared.send(Box::new(|model, ui| model.shared.rename_playlist(ui, "Mix")));
    until(&mut harness, "Rename Mix");
    harness.settle();
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("Party");
    harness.key(cpui::Key::Enter);
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Party".into()) && idle(gui));
    assert_eq!(harness.app.shared.refusals.list[0].playlist, "Party");
}

#[test]
fn a_typed_value_of_a_setting_is_shown_while_it_is_saved() {
    let (client, mut harness) = start();
    settings::show_choice(&client, &mut harness);
    let error = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "UsageError", "message": "No such format", "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("config set".into(), error));
    let line = "config set -- made.up \"opus\"";
    *client.held.lock().unwrap() = Some(line.into());
    harness.click(Role::ComboBox, "Old songs");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("opus");
    harness.settle();
    harness.key(cpui::Key::Enter);
    draw_until(&mut harness, line, |_| *client.waits.lock().unwrap() == 1);
    assert_eq!(field(&harness, "Old songs").as_deref(), Some("opus"));
    *client.held.lock().unwrap() = None;
    until(&mut harness, "No such format");
    draw_until(&mut harness, "what is saved", |harness| {
        field(harness, "Old songs").as_deref() == Some("KEEP")
    });
}

/// Windows has no file called "CON", and neither system has one that ends with a dot here.
#[test]
fn the_field_takes_the_name_that_musicctl_gave_and_the_next_song_goes_there() {
    for (typed, saved) in [("CON", "CON_"), ("Gym.", "Gym")] {
        let (client, mut harness) = form(Setup::new());
        type_playlist(&mut harness, typed);
        harness.key(cpui::Key::Enter);
        harness.settle();
        playlists(&client, &["Mix", saved]);
        let results = json!([{"playlist": saved, "status": "added", "position": 1}]);
        answer(&client, "add", json!({"track": "Bahr.mp3", "results": results}));
        harness.click(Role::Button, "Add");
        until(&mut harness, &format!("Added Mira - Bahr to {saved}"));
        wait(&mut harness, idle);
        assert_eq!(field(&harness, "Playlist").as_deref(), Some(saved), "{typed}");
        calls(&client);
        harness.click(Role::TextInput, "Song");
        harness.type_text("Mira - Nahr");
        harness.key(cpui::Key::Enter);
        let asked = until_called(&client, &mut harness, "add");
        assert_eq!(asked, [format!("add --playlist={saved} -- Mira - Nahr")]);
    }
}

#[test]
fn a_new_or_renamed_playlist_is_told_and_chosen_by_the_name_that_it_got() {
    let (client, mut harness) = form(Setup::new());
    type_playlist(&mut harness, "Mix");
    harness.key(cpui::Key::Enter);
    harness.settle();
    playlists(&client, &["Other", "Road_trip"]);
    answer(&client, "playlist rename", json!({"playlist": "Road_trip", "from": "Mix"}));
    harness.app.shared.send(Box::new(|model, ui| model.shared.rename_playlist(ui, "Mix")));
    until(&mut harness, "Rename Mix");
    harness.settle();
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("Road/trip");
    harness.key(cpui::Key::Enter);
    until(&mut harness, "Renamed Mix to Road_trip");
    wait(&mut harness, idle);
    harness.app.page = Page::Discover;
    harness.settle();
    assert_eq!(field(&harness, "Playlist").as_deref(), Some("Road_trip"));

    client.answers.lock().unwrap().retain(|(line, _)| line != "list");
    playlists(&client, &["Other", "Road_trip", "CON_"]);
    answer(&client, "playlist create", json!({"playlist": "CON_"}));
    harness.app.shared.send(Box::new(|model, ui| model.shared.create_playlist(ui)));
    until(&mut harness, "New playlist");
    harness.settle();
    harness.type_text("CON");
    harness.key(cpui::Key::Enter);
    until(&mut harness, "Created CON_");
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("CON_".into()) && idle(gui));
}

/// "Road/trip" is stored as "Road_trip": its songs were replaced without a question.
#[test]
fn a_saved_result_asks_before_it_replaces_a_playlist_that_is_written_otherwise() {
    let (client, mut harness) = start();
    playlists(&client, &["Mix", "Road_trip"]);
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.has(&Source::Playlist("Road_trip".into())));
    answer(&client, "undo --list", json!({"playlist": "Road_trip", "versions": []}));
    harness.app.shared.send(Box::new(|model, ui| model.shared.save_found(ui, &[])));
    until(&mut harness, "Save as playlist");
    harness.settle();
    harness.type_text("Road/trip");
    harness.key(cpui::Key::Enter);
    until(&mut harness, "Replace Road_trip?");
    harness.settle();
    assert!(!calls(&client).iter().any(|line| line.starts_with("import")));
    harness.click(Role::Button, "Replace");
    let asked = until_called(&client, &mut harness, "import");
    assert!(asked[0].starts_with("import --replace --playlist=Road_trip -- "), "{asked:?}");
}

#[test]
fn a_new_smart_playlist_is_not_saved_over_a_playlist_that_is_written_otherwise() {
    let (client, mut harness) = super::features::start_smart();
    playlists(&client, &["Mix", "Road_trip"]);
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.has(&Source::Playlist("Road_trip".into())));
    answer(&client, "undo --list", json!({"playlist": "Road_trip", "versions": []}));
    harness.click(Role::Button, "New smart playlist");
    harness.click(Role::MenuItem, "Forgotten");
    harness.settle();
    harness.click(Role::TextInput, "Name");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("Road/trip");
    harness.settle();
    harness.click(Role::Button, "Save and build");
    until(&mut harness, "It is saved as “Road_trip”. There is a playlist of this name.");
    assert!(harness.get(Role::Button, "Save and build").node.is_disabled());
    assert!(!calls(&client).iter().any(|line| line.starts_with("smart save")));
}

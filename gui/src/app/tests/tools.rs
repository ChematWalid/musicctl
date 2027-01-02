//! What is used now and then: each asks Tarab for what its button says.

use super::features::{answer, until, until_called};
use super::*;

fn maintenance(tab: &str) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    open_tool(&mut harness, "Maintenance");
    harness.click(Role::Tab, tab);
    harness.settle();
    (client, harness)
}

/// Chooses `item` in the menu "More" of the playlist that is open.
fn more(harness: &mut Harness<Gui>, item: &str) {
    harness.click(Role::Button, "More");
    harness.click(Role::MenuItem, item);
    harness.settle();
}

#[test]
fn tags_are_written_after_a_question() {
    let (client, mut harness) = maintenance("Tags");
    calls(&client);
    harness.click(Role::Button, "Start: Titles, albums and years");
    until(&mut harness, "Titles, albums and years: change the files?");
    harness.settle();
    assert!(calls(&client).is_empty(), "not before the answer");
    harness.click(Role::Button, "Start");
    assert_eq!(until_called(&client, &mut harness, "tag"), ["tag clean"]);

    harness.click(Role::CheckBox, "Genres and volume: also replace the values that are there");
    harness.click(Role::Button, "Start: Genres");
    until(&mut harness, "Genres: change the files?");
    harness.settle();
    harness.click(Role::Button, "Start");
    assert_eq!(until_called(&client, &mut harness, "tag"), ["tag genres --overwrite"]);
}

#[test]
fn other_playlists_are_added_to_one() {
    let (client, mut harness) = start();
    more(&mut harness, "Add other playlists…");
    assert!(shows(&harness, "to the top or the bottom, as Settings > Library says"));
    picture(&harness, "merge");
    harness.click(Role::ComboBox, "Playlists");
    harness.settle();
    harness.click(Role::ListBoxOption, "Other");
    harness.key(cpui::Key::Escape);
    harness.settle();
    calls(&client);
    harness.click(Role::Button, "Add");
    let lines = until_called(&client, &mut harness, "merge");
    assert_eq!(lines, ["merge --playlist=Mix --no-dupes -- Other"]);
}

/// It is saved under another name than the typed one. The playlists were asked for before it was made, and
/// that answer, without it, comes when it is open.
#[test]
fn a_part_of_a_playlist_becomes_a_new_one_and_stays_open() {
    let (client, mut harness) = start();
    *client.held.lock().unwrap() = Some("list".into());
    harness.app.shared.stale = true;
    draw_until(&mut harness, "the playlists are asked for", |_| *client.waits.lock().unwrap() == 1);
    answer(&client, "list", json!([{"name": "Mix", "tracks": 3}, {"name": "Mix_part", "tracks": 1}]));
    answer(&client, "list -", json!([{"index": 1, "label": "A - One", "title": "One", "file": "One.mp3"}]));
    answer(&client, "slice", json!({"playlist": "Mix_part", "tracks": 1}));

    more(&mut harness, "New playlist from this…");
    harness.click(Role::TextInput, "Name");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("Mix/part");
    harness.click(Role::TextInput, "Artist contains");
    harness.type_text("Mira");
    calls(&client);
    harness.click(Role::Button, "Create");
    let lines = until_called(&client, &mut harness, "slice");
    assert_eq!(lines, ["slice --into=Mix/part --artist=Mira -- Mix"]);
    let made = Source::Playlist("Mix_part".into());
    wait(&mut harness, |gui| gui.browse.source == made && !gui.browse.tracks.loading);

    *client.held.lock().unwrap() = None;
    wait(&mut harness, idle);
    assert!(harness.app.shared.has(&made), "the list was read again");
    assert_eq!(harness.app.browse.source, made);
}

#[test]
fn a_playlist_is_compared_with_its_copy_on_a_service() {
    let (client, mut harness) = start();
    answer(&client, "diff", json!({"playlist": "Mix", "added": ["Mira - Bahr"]}));
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Tab, "Push and pull");
    harness.settle();
    calls(&client);
    harness.click(Role::Button, "Compare");
    harness.settle();
    assert!(calls(&client).is_empty(), "first a playlist has to be chosen");
    harness.click(Role::ComboBox, "Playlists to pull");
    harness.settle();
    harness.click(Role::ListBoxOption, "Mix");
    harness.key(cpui::Key::Escape);
    harness.settle();
    harness.click(Role::Button, "Compare");
    assert_eq!(until_called(&client, &mut harness, "diff"), ["diff --remote=ytmusic -- Mix"]);
    until(&mut harness, "Mira - Bahr");
}

#[test]
fn a_backup_is_restored_after_a_question() {
    let (client, mut harness) = maintenance("Backup");
    calls(&client);
    assert!(shows(&harness, "settings and themes in one file"));
    assert!(shows(&harness, "settings and themes with those of the backup"));
    harness.click(Role::Button, "Choose a backup…");
    harness.settle();
    harness.app.shared.choose_there(vec!["/tmp/old.tar.gz".into()]);
    until(&mut harness, "Restore this backup?");
    assert!(shows(&harness, "Replaces your playlists, settings and themes"));
    harness.settle();
    assert!(calls(&client).is_empty(), "not before the answer");
    answer(&client, "restore", json!({"themes_not_used": ["Night: colours must be like #1a7f5a"]}));
    harness.click(Role::Button, "Restore");
    assert_eq!(until_called(&client, &mut harness, "restore"), ["restore -- /tmp/old.tar.gz"]);
    until(&mut harness, "Some themes were not restored");
    assert!(shows(&harness, "Night: colours must be like #1a7f5a. They are still in the backup"));
}

#[test]
fn plugins_are_listed_with_what_is_wrong_with_them() {
    let (client, mut harness) = start();
    let files = json!([{"file": "radio.py", "problem": "No module named x", "adds": {}}]);
    answer(&client, "plugins", json!({"directory": "/plugins", "state": "loaded", "files": files}));
    open_tool(&mut harness, "Maintenance");
    harness.click(Role::Tab, "Plugins");
    assert_eq!(until_called(&client, &mut harness, "plugins"), ["plugins"]);
    let told = |harness: &Harness<Gui>, text: &str| {
        harness
            .all(Role::Definition)
            .iter()
            .any(|it| it.name() == Some(text) || it.node.value() == Some(text))
            || shows(harness, text)
    };
    draw_until(&mut harness, "the plugin", |harness| told(harness, "radio.py"));
    assert!(told(&harness, "No module named x"));
}

#[test]
fn a_song_that_was_added_by_hand_is_unpinned() {
    let (client, mut harness) = start();
    let row = |index, title: &str, pinned| {
        json!({"index": index, "label": format!("A - {title}"), "artist": "A", "title": title,
               "file": format!("{title}.mp3"), "pinned": pinned})
    };
    answer(&client, "list -- Mix", json!([row(1, "One", false), row(2, "Two", true)]));
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| {
        idle(gui) && gui.browse.tracks.value.as_ref().is_some_and(|tracks| tracks.len() == 2)
    });
    calls(&client);
    choose(&mut harness, 1, "Let a sync remove it");
    assert_eq!(until_called(&client, &mut harness, "unpin"), ["unpin -- Mix Two.mp3"]);
}

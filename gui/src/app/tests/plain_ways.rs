//! What is done at once, what a field or a button says, and how a list is left.

use cpui::Key;

use super::features::{start_query, until, until_called};
use super::*;
use crate::state::asked::PlaylistAction;

fn sent(client: &Fake, start: &str) -> Vec<String> {
    calls(client).into_iter().filter(|line| line.starts_with(start)).collect()
}

#[test]
fn several_songs_are_removed_at_once_and_undo_brings_them_back() {
    let (client, mut harness) = start();
    harness.click_at(harness.all(Role::Row)[1].center());
    harness.app.browse.select([0, 2]);
    harness.settle();
    calls(&client);
    harness.click(Role::Button, "Remove");
    until(&mut harness, "Removed 2 songs from Mix");
    wait(&mut harness, idle);
    assert_eq!(sent(&client, "playlist drop"), ["playlist drop -- Mix 1 3"]);
    assert!(harness.app.browse.selection.is_empty());
    harness.click(Role::Button, "Undo");
    until_called(&client, &mut harness, "undo -- Mix");
}

#[test]
fn a_second_press_does_not_remove_the_song_that_moved_up() {
    let (client, mut harness) = start();
    calls(&client);
    harness.app.shared.send(Box::new(|model, ui| {
        model.browse.select([0]);
        model.shared.stale = true;
        model.browse.remove(ui, &mut model.shared);
        model.shared.stale = false;
        model.browse.remove(ui, &mut model.shared);
        model.browse.remove(ui, &mut model.shared);
    }));
    until(&mut harness, "Removed “");
    wait(&mut harness, idle);
    assert_eq!(sent(&client, "playlist drop"), ["playlist drop -- Mix 1"]);
}

#[test]
fn a_playlist_is_deleted_at_once_and_undo_brings_it_back() {
    let (client, mut harness) = start();
    calls(&client);
    for (width, height) in [(1366, 768), (1200, 760)] {
        harness.resize(width, height);
        harness.settle();
        harness.click(Role::Button, "More");
        harness.settle();
        let (item, menu) = (harness.get(Role::MenuItem, "Delete").rect(), harness.all(Role::Menu)[0].rect());
        assert!(item.bottom() <= menu.bottom(), "{item:?} is cut off by {menu:?} at {width}x{height}");
        if height == 768 {
            harness.key(cpui::Key::Escape);
            harness.settle();
        }
    }
    harness.click(Role::MenuItem, "Delete");
    assert_eq!(until_called(&client, &mut harness, "playlist delete")[0], "playlist delete -- Mix");
    until(&mut harness, "Deleted Mix");
    wait(&mut harness, |gui| !gui.shared.editing);
    harness.click(Role::Button, "Undo");
    until_called(&client, &mut harness, "undo -- Mix");
}

#[test]
fn the_words_of_a_query_are_there_after_a_result() {
    let (_, mut harness) = start_query("library", &[("library", "source")]);
    harness.click(Role::Button, "All words");
    until(&mut harness, "Write steps with");
    assert!(harness.app.model.query.result.value.is_none());
    assert_eq!(harness.get(Role::MultilineTextInput, "Query").node.value(), Some("library"));
    assert!(harness.find(Role::Button, "All words").is_none());
}

#[test]
fn enter_imports_a_named_file() {
    let (client, mut harness) = start();
    harness.app.shared.send(Box::new(|model, ui| {
        model.add_files(ui, vec!["/music/a.m3u8".into()]);
    }));
    harness.settle();
    harness.click(Role::TextInput, "Playlist");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("New");
    harness.key(Key::Enter);
    let line = until_called(&client, &mut harness, "import")[0].clone();
    assert_eq!(line, "import --playlist=New -- /music/a.m3u8");
    harness.settle();
    assert!(harness.find(Role::TextInput, "Playlist").is_none(), "the dialog is closed");
}

#[test]
fn a_part_of_a_playlist_needs_another_name_and_says_so() {
    let (_, mut harness) = start();
    harness.app.shared.send(Box::new(|model, ui| model.on_playlist(ui, "Mix", PlaylistAction::Slice)));
    harness.settle();
    harness.click(Role::TextInput, "Name");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("Mix");
    harness.settle();
    let why = harness.get(Role::TextInput, "Name").node.description().unwrap_or_default().to_string();
    assert_eq!(why, "Choose another name: the songs come from this playlist.");
    assert!(harness.get(Role::Button, "Create").node.is_disabled());
    picture(&harness, "slice-same-name");
}

#[test]
fn a_job_is_called_as_the_service_calls_itself() {
    let (client, mut harness) = start();
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Tab, "Push and pull");
    harness.settle();
    calls(&client);
    harness.click(Role::Button, "Pull");
    until_called(&client, &mut harness, "pull");
    assert_eq!(client.titles.lock().unwrap().last().unwrap(), "Pull from YouTube Music");
}

#[test]
fn each_rule_opens_with_its_own_conditions() {
    let (_, mut harness) = super::features::start_smart();
    let mut write = |rule: Value| {
        harness.app.model.smart.write(serde_json::from_value(rule).unwrap(), false);
        harness.advance(std::time::Duration::from_secs(1));
        harness.find(Role::TextInput, "Title").is_some()
    };
    assert!(!write(json!({"name": "Plain", "limit": 5})));
    assert!(write(json!({"name": "Titled", "title": "live"})));
}

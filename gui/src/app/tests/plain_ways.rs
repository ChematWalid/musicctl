//! What is done at once, what a field or a button says, and how a list is left.

use cpui::Key;

use super::features::{answer, start_query, until, until_called};
use super::*;
use crate::state::playlists::SLICE;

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
    harness.click(Role::Button, "More");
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
    assert_eq!(harness.get(Role::MultilineTextInput, "Query").node.value().as_deref(), Some("library"));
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
    harness.app.shared.send(Box::new(|_, ui| ui.open_dialog(SLICE)));
    harness.settle();
    harness.click(Role::TextInput, "Name");
    harness.type_text("Mix");
    harness.settle();
    assert!(shows(&harness, "Choose another name: the songs come from this playlist."));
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
fn a_column_says_what_is_in_it() {
    let (client, mut harness) = start();
    let artist = json!({"name": "Ann", "tracks": 3, "albums": 2, "plays": 1, "file": "One.mp3"});
    let album =
        json!({"name": "Red", "artist": "Ann", "tracks": 3, "year": 2016, "plays": 1, "file": "One.mp3"});
    answer(&client, "artists", json!([artist]));
    answer(&client, "albums", json!([album]));
    for (page, column, value) in [(Page::Artists, "Albums", "2 albums"), (Page::Albums, "Year", "2016")] {
        harness.app.page = page;
        until(&mut harness, value);
        let names: Vec<_> =
            harness.all(Role::ColumnHeader).iter().filter_map(|it| it.name().map(str::to_owned)).collect();
        assert!(names.contains(&column.to_owned()), "{names:?}");
    }
}

//! What the tags of a song say, in a dialog.

use super::features::{answer, until, until_called};
use super::*;

const SAID: &str = "They are written into the file.";

fn said(artist: Value) -> Value {
    json!({"title": "Two", "artist": "Ann, Ben", "file": "Two.mp3",
           "tags": {"title": ["Two"], "artist": artist, "album": [], "year": ["2016"], "genre": ["Pop"]}})
}

fn open() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "show", said(json!(["Ann", "Ben"])));
    choose(&mut harness, 1, "Edit tags…");
    until(&mut harness, SAID);
    harness.settle();
    calls(&client);
    (client, harness)
}

fn write(harness: &mut Harness<Gui>, field: &str, words: &str) {
    harness.click(Role::TextInput, field);
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text(words);
    harness.settle();
}

#[test]
fn the_tags_of_a_song_are_edited_and_that_is_undone_and_redone() {
    let (client, mut harness) = open();
    picture(&harness, "tags");
    harness.resize(900, 480);
    harness.settle();
    picture(&harness, "tags-small");
    assert!(harness.get(Role::Button, "Save").rect().bottom() < 480.0);
    harness.resize(1200, 760);
    harness.settle();
    assert!(harness.get(Role::Button, "Save").node.is_disabled(), "nothing was changed");
    write(&mut harness, "Artist", "Ann; ليل");
    write(&mut harness, "Album", "Red");
    harness.click(Role::Button, "Save");
    let edit = "tag edit --artist=Ann --artist=ليل --album=Red -- Two.mp3";
    assert_eq!(until_called(&client, &mut harness, "tag")[0], edit);
    until(&mut harness, "Saved the tags of Two");
    assert!(!shows(&harness, SAID));
    wait(&mut harness, idle);
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo")[0], "undo --tags=Two.mp3");
    until(&mut harness, "The tags are as they were");
    wait(&mut harness, idle);
    harness.click(Role::Button, "Redo");
    assert_eq!(until_called(&client, &mut harness, "undo")[0], "undo --tags=Two.mp3");
}

#[test]
fn what_is_refused_stays_in_the_dialog() {
    let (client, mut harness) = open();
    write(&mut harness, "Title", " ");
    assert!(harness.get(Role::Button, "Save").node.is_disabled(), "a song needs a title");
    write(&mut harness, "Title", "New");
    write(&mut harness, "Year", "soon");
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "UsageError", "message": "Not a year: 'soon'.", "exit_code": 2}});
    client.answers.lock().unwrap().push(("tag edit".into(), refused));
    harness.key(cpui::Key::Enter);
    until(&mut harness, "Not a year: 'soon'.");
    harness.settle();
    assert!(shows(&harness, SAID));
    assert_eq!(harness.app.model.forms.tags.now[0], "New", "what was typed is kept");
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert!(!shows(&harness, SAID));
}

#[test]
fn a_file_without_tags_says_so() {
    let (client, mut harness) = start();
    answer(&client, "show", json!({"title": "Two", "file": "Two.wav", "tags": null}));
    choose(&mut harness, 1, "Edit tags…");
    until(&mut harness, "Two is a file without tags that can be changed.");
    assert!(!shows(&harness, SAID));
}

#[test]
fn the_details_of_a_song_lead_to_its_tags() {
    let (client, mut harness) = start();
    answer(&client, "show", said(json!(["Ann"])));
    harness.click(Role::Button, "Show details");
    harness.settle();
    harness.click_at(harness.all(Role::Row)[1].center());
    wait(&mut harness, |gui| gui.browse.details.value.is_some());
    harness.click(Role::Button, "Edit tags…");
    until(&mut harness, SAID);
}

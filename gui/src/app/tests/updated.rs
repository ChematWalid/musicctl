//! The first start of a new version: the GUI is where it was, and says what is new.

use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;

use cpui::Key;
use cpui_test::Role;
use serde_json::{Value, json};

use super::features::{answer, until};
use super::updates::{pictures, update};
use super::{Fake, Harness, Window, calls, draw_until, play, shows, start, wait};
use crate::nav::Page;
use crate::state::client::Client;
use crate::state::news::{NEWS, VERSION};

const TITLE: &str = "What is new in musicctl";

/// What musicctl says about the version that runs, with these `changes`.
fn own(changes: &Value) -> Value {
    let mut all =
        json!({"installed": VERSION, "newest": VERSION, "is_newer": false, "ready": false, "looked": false});
    all.as_object_mut().unwrap().extend(changes.as_object().unwrap().clone());
    update(all)
}

/// The first start of this version after `before`, with these answers to a look when it is due and to one by hand.
pub fn first_start(
    name: &str,
    before: &Value,
    due: Value,
    now: Value,
) -> (PathBuf, Arc<Fake>, Harness<super::Gui>) {
    let (path, client) = (left(name, before), Arc::new(Fake::default()));
    answer(&client, "update check", now);
    answer(&client, "update check --if-due", due);
    let mut harness = Harness::new(super::Gui::new(client.clone(), Window::load(Some(path.clone()))));
    harness.resize(1200, 760);
    (path, client, harness)
}

/// The state of the GUI that was here before, in a folder of its own.
fn left(name: &str, state: &Value) -> PathBuf {
    let folder = std::env::temp_dir().join(format!("musicctl-gui-updated-{}-{name}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    std::fs::write(folder.join("window.json"), state.to_string()).unwrap();
    folder.join("window.json")
}

fn is_open(harness: &Harness<super::Gui>) -> bool {
    shows(harness, TITLE)
}

#[test]
fn after_an_update_the_gui_is_where_it_was_and_shows_once_what_is_new() {
    for (name, before) in
        [("old", json!({"page": "stats"})), ("known", json!({"page": "stats", "version": "0.0.9"}))]
    {
        let (path, _, mut harness) = first_start(name, &before, own(&json!({})), Value::Null);
        until(&mut harness, TITLE);
        harness.settle();
        assert_eq!(harness.app.page, Page::Stats);
        assert!(shows(&harness, &format!("Updated to musicctl {VERSION}")), "{before}");
        assert!(harness.find(Role::Heading, "Themes").is_some());
        assert_eq!(
            harness.focused().and_then(|it| it.name().map(str::to_owned)).as_deref(),
            Some("What is new")
        );
        harness.click(Role::Button, "Close");
        harness.settle();
        assert!(!is_open(&harness) && !shows(&harness, "Updated to"), "there is no message too");

        harness.advance(Duration::from_millis(1100));
        harness.frame();
        assert!(!Window::load(Some(path.clone())).updated);
        std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
    }
}

#[test]
fn what_is_new_is_good_in_every_look_and_enter_or_escape_closes_it() {
    for key in [Key::Enter, Key::Escape] {
        let (path, _, mut harness) = first_start("looks", &json!({}), own(&json!({})), Value::Null);
        until(&mut harness, TITLE);
        pictures(&mut harness, "updated-dialog", |harness| {
            let (close, size) = (harness.get(Role::Button, "Close").rect(), harness.app.window.state.size);
            assert!(close.bottom() <= size.1 && close.right() <= size.0, "{close:?} {size:?}");
            assert!(harness.get(Role::Link, "Read it on GitHub").rect().bottom() <= size.1);
        });
        harness.key(key);
        harness.settle();
        assert!(!is_open(&harness), "{key:?}");
        std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
    }
}

#[test]
fn notes_that_are_not_remembered_are_asked_for_once() {
    let old = own(&json!({"newest": "0.0.9"}));
    let (path, _, mut harness) = first_start("asked", &json!({}), old, own(&json!({"looked": true})));
    until(&mut harness, TITLE);
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}

/// Nobody is told of a network that is not there, and whoever wants no looks at GitHub has none.
#[test]
fn without_notes_a_message_has_it_in_one_line() {
    let old = |mode: &str| own(&json!({"newest": "0.0.9", "mode": mode}));
    for (mode, now) in [("ask", Value::Null), ("off", own(&json!({"looked": true})))] {
        let (path, _, mut harness) = first_start("short", &json!({}), old(mode), now);
        until(&mut harness, NEWS.1);
        assert!(shows(&harness, &format!("Updated to musicctl {VERSION}")), "{mode}");
        assert!(harness.find(Role::Button, "What is new").is_some(), "{mode}");
        assert!(!is_open(&harness), "{mode}");
        assert!(harness.app.model.updates.now.error.is_none(), "{mode}");
        std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
    }
}

#[test]
fn what_is_new_waits_for_the_setup_and_for_another_dialog() {
    let setup = json!({"page": "setup", "guide": 1});
    let (path, _, mut harness) = first_start("waits", &setup, own(&json!({})), Value::Null);
    harness.app.shared.send(Box::new(|model, ui| model.shared.ask(ui, "Really?", "", "Yes", |_, _| {})));
    draw_until(&mut harness, "the notes", |harness| harness.app.model.updates.release().is_some());
    harness.settle();
    assert!(!is_open(&harness), "the setup is not left for it");
    harness.app.page = Page::Home;
    harness.settle();
    assert!(!is_open(&harness), "the question is in front");
    harness.click(Role::Button, "Cancel");
    until(&mut harness, TITLE);
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}

#[test]
fn a_new_user_is_told_of_no_update() {
    let (_, harness) = start();
    assert!(!shows(&harness, "Updated to") && !is_open(&harness));
}

/// The installer ends the GUI, and the music goes on.
#[test]
fn a_gui_that_was_ended_has_noted_whose_music_plays() {
    let folder = std::env::temp_dir().join(format!("musicctl-gui-ended-{}", std::process::id()));
    let path = folder.join("window.json");
    let client = Arc::new(Fake::default());
    let mut harness = Harness::new(super::Gui::new(client.clone(), Window::load(Some(path.clone()))));
    client.own_player(Some("mpv"));
    play(&client, &mut harness, "Song.mp3", 1.0);
    harness.advance(Duration::from_millis(1100));
    harness.frame();
    let left = Window::load(Some(path)).state.left_playing;
    assert_eq!(left.as_deref(), Some("mpv"));

    calls(&client);
    client.own_player(None);
    play(&client, &mut harness, "Two.mp3", 1.0);
    wait(&mut harness, |gui| gui.window.state.left_playing.is_none());
    assert_eq!(calls(&client), ["own nothing"], "what it gave up it does not take again");
    std::fs::remove_dir_all(folder).unwrap();
}

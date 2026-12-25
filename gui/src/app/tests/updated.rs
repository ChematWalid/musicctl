//! The first start of a new version: the GUI is where it was, and says what is new.

use std::sync::Arc;
use std::time::Duration;

use cpui_test::Role;
use serde_json::json;

use super::basics::restart;
use super::features::answer;
use super::{Fake, Harness, Window, calls, play, shows, start, wait};
use crate::nav::Page;
use crate::state::client::Client;
use crate::state::news::{NEWS, VERSION};

#[test]
fn after_an_update_the_gui_is_where_it_was_and_says_once_what_is_new() {
    for before in [json!({"page": "stats"}), json!({"page": "stats", "version": "0.0.9"})] {
        let (path, _, mut harness) = restart("updated", &before);
        assert_eq!(harness.app.page, Page::Stats);
        assert!(shows(&harness, &format!("Updated to musicctl {VERSION}")), "{before}");
        assert!(shows(&harness, NEWS.1));
        assert!(harness.find(Role::Button, "What is new").is_some());
        super::picture(&harness, "updated");

        harness.advance(Duration::from_millis(1100));
        harness.frame();
        let (saved, text) = (Window::load(Some(path.clone())), std::fs::read_to_string(&path).unwrap());
        assert!(!saved.updated);
        let (_, _, again) = restart("updated", &serde_json::from_str(&text).unwrap());
        assert!(!shows(&again, "Updated to"));
        std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
    }
}

#[test]
fn a_new_user_is_told_of_no_update() {
    let (_, harness) = start();
    assert!(!shows(&harness, "Updated to"));
}

/// The player says that `file` plays, also to whoever asks: an answer may come after the event.
fn plays(client: &Fake, harness: &mut Harness<super::Gui>, file: &str) {
    let now = json!({"player": "mpv", "state": "playing", "title": "Song", "file": file, "position": 1.0,
        "duration": 200.0, "can_seek": true});
    answer(client, "player status", now);
    play(client, harness, file, 1.0);
}

/// The installer ends the GUI, and the music goes on.
#[test]
fn a_gui_that_was_ended_has_noted_whose_music_plays() {
    let folder = std::env::temp_dir().join(format!("musicctl-gui-ended-{}", std::process::id()));
    let path = folder.join("window.json");
    let client = Arc::new(Fake::default());
    let mut harness = Harness::new(super::Gui::new(client.clone(), Window::load(Some(path.clone()))));
    client.own_player(Some("mpv"));
    plays(&client, &mut harness, "Song.mp3");
    harness.advance(Duration::from_millis(1100));
    harness.frame();
    let left = Window::load(Some(path)).state.left_playing;
    assert_eq!(left.as_deref(), Some("mpv"));

    calls(&client);
    client.own_player(None);
    plays(&client, &mut harness, "Two.mp3");
    wait(&mut harness, |gui| gui.window.state.left_playing.is_none());
    assert_eq!(calls(&client), ["own nothing"], "what it gave up it does not take again");
    std::fs::remove_dir_all(folder).unwrap();
}

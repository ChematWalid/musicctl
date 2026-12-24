//! The ways of a user from start to end, by clicks and keys: no page may be the end of one.

use super::features::{answer, until, until_called};
use super::home::home;
use super::*;

const LINK: &str = "https://youtu.be/aaaaaaaaaaa";

fn lists(client: &Fake, rows: &Value) {
    client.answers.lock().unwrap().insert(0, ("list".into(), json!({"ok": true, "data": rows, "meta": {}})));
}

/// "Gym" is open and has nothing in it; `kind` and `rule` as `list` tells them.
fn empty_playlist(more: &Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let mut gym = json!({"name": "Gym", "tracks": 0});
    gym.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
    lists(&client, &json!([{"name": "Mix", "tracks": 3}, gym]));
    answer(&client, "list -- Gym", json!([]));
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.has(&Source::Playlist("Gym".into())));
    harness.click(Role::Link, "Gym");
    wait(&mut harness, |gui| idle(gui) && gui.browse.source == Source::Playlist("Gym".into()));
    calls(&client);
    (client, harness)
}

#[test]
fn an_empty_playlist_gets_its_first_song_and_plays() {
    let (client, mut harness) = empty_playlist(&json!({}));
    picture(&harness, "empty-playlist");
    harness.click(Role::Button, "Add a song by name or link");
    until(&mut harness, "It is downloaded if");
    harness.settle();
    assert_eq!(harness.get(Role::ComboBox, "Playlist").node.value(), Some("Gym"), "nobody types it again");
    let added =
        json!({"track": "Bahr.mp3", "results": [{"playlist": "Gym", "status": "added", "position": 1}]});
    answer(&client, "add", added);
    harness.click(Role::TextInput, "Song");
    harness.type_text(LINK);
    harness.key(cpui::Key::Enter);
    assert_eq!(until_called(&client, &mut harness, "add"), [format!("add --playlist=Gym -- {LINK}")]);
    let row =
        json!([{"index": 1, "label": "Mira - Bahr", "artist": "Mira", "title": "Bahr", "file": "Bahr.mp3"}]);
    answer(&client, "list -- Gym", row);
    harness.click(Role::Button, "Open");
    until(&mut harness, "Bahr");
    harness.settle();
    calls(&client);
    harness.click(Role::Button, "Play");
    let played = until_called(&client, &mut harness, "play");
    assert!(played[0].starts_with("play --background") && played[0].ends_with("-- Gym"), "{played:?}");
}

#[test]
fn an_empty_playlist_leads_to_the_songs_that_are_there() {
    let (_, mut harness) = empty_playlist(&json!({}));
    harness.click(Role::Button, "Choose from the library");
    wait(&mut harness, |gui| gui.browse.source == Source::Library);
}

#[test]
fn an_empty_smart_playlist_leads_to_its_rule() {
    let (_, mut harness) = empty_playlist(&json!({"kind": "smart", "rule": "Gym"}));
    assert!(harness.find(Role::Button, "Add a song by name or link").is_none(), "only its rule fills it");
    harness.click(Role::Button, "Change its rule");
    wait(&mut harness, |gui| gui.page == Page::Smart);
}

#[test]
fn pages_about_music_lead_to_it_when_there_is_none() {
    let (client, mut harness) = home(&json!({"greeting": "Hello", "songs": 0, "plays": 0, "sections": []}));
    harness.app.page = Page::Playing;
    harness.settle();
    picture(&harness, "nothing-playing");
    harness.click(Role::Button, "Open the library");
    wait(&mut harness, |gui| gui.page == Page::Tracks && gui.browse.source == Source::Library);
    answer(&client, "artists", json!([]));
    harness.app.page = Page::Artists;
    until(&mut harness, "Nothing here yet");
    harness.settle();
    picture(&harness, "no-artists");
    harness.click(Role::Button, "Add songs from a folder");
    harness.settle();
    assert_ne!(harness.app.page, Page::Artists);
}

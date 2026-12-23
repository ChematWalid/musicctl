//! Hearts: at once, back after a failure, and wherever a song is.

use cpui::Shortcut;

use super::features::{answer, until, until_called};
use super::*;

/// "Mix" with "One" liked, while "Two" plays.
fn start_liked() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "liked", json!({"playlist": "Liked", "files": ["One.mp3"]}));
    answer(&client, "like --", json!({"playlist": "Liked"}));
    answer(&client, "unlike --", json!({"playlist": "Liked"}));
    client.say(json!({"type": "library", "playlists": null}));
    client.say(json!({"type": "player", "player": "mpv", "state": "playing", "title": "Two", "artist": "A",
                      "file": "Two.mp3"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.likes.has("One.mp3") && gui.player.now.has_song());
    calls(&client);
    (client, harness)
}

fn hearts(harness: &Harness<Gui>, name: &str) -> usize {
    harness.all(Role::Button).iter().filter(|it| it.name() == Some(name)).count()
}

fn press(harness: &mut Harness<Gui>, keys: &str) {
    harness.shortcut(Shortcut::parse(keys).unwrap());
}

#[test]
fn a_key_likes_the_song_that_plays_and_undo_takes_it_back() {
    let (client, mut harness) = start_liked();
    // "One" is there twice; the bar has "Two".
    assert_eq!((hearts(&harness, "Remove from Liked"), hearts(&harness, "Like")), (2, 1));
    let heart = harness.get(Role::Button, "Like");
    assert_eq!(heart.node.toggled(), Some(cpui::accesskit::Toggled::False));
    press(&mut harness, "l");
    assert!(harness.app.shared.likes.has("Two.mp3"), "before musicctl answers");
    assert_eq!(until_called(&client, &mut harness, "like"), ["like -- Two.mp3"]);
    assert_eq!(harness.all(Role::Status).len(), 0, "no words for it");
    press(&mut harness, "ctrl-z");
    until_called(&client, &mut harness, "undo -- Liked");
}

#[test]
fn a_heart_goes_back_when_it_failed() {
    let (client, mut harness) = start_liked();
    client.answers.lock().unwrap().insert(
        0,
        (
            "like --".into(),
            json!({"ok": false, "data": null, "error":
        {"type": "MusicctlError", "message": "The library is busy.", "exit_code": 1}, "meta": {}}),
        ),
    );
    harness.click(Role::Button, "Like");
    until(&mut harness, "The library is busy.");
    assert!(!harness.app.shared.likes.has("Two.mp3"));
}

#[test]
fn the_heart_of_a_row_and_its_menu() {
    let (client, mut harness) = start_liked();
    let rows = harness.all(Role::Row);
    harness.move_to(rows[1].center());
    harness.settle();
    assert_eq!(hearts(&harness, "Like"), 2, "in the row too");
    let row = rows[1].rect();
    let all = harness.all(Role::Button);
    let heart = all.iter().find(|it| it.name() == Some("Like") && row.contains(it.center().0, it.center().1));
    harness.click_at(heart.unwrap().center());
    assert_eq!(until_called(&client, &mut harness, "like"), ["like -- Two.mp3"]);
    choose(&mut harness, 0, "Remove from Liked");
    assert_eq!(until_called(&client, &mut harness, "unlike"), ["unlike -- One.mp3"]);
    assert!(!shows(&harness, "Undo"));
}

#[test]
fn unliking_in_the_liked_playlist_offers_undo() {
    let (client, mut harness) = start_liked();
    answer(&client, "list", json!([{"name": "Liked", "tracks": 1}]));
    client.answers.lock().unwrap().rotate_left(1);
    answer(
        &client,
        "list --where",
        json!([{"index": 1, "label": "A - One", "title": "One", "file": "One.mp3"}]),
    );
    answer(&client, "list -- Liked", json!([{"index": 1, "label": "A - One", "file": "One.mp3"}]));
    harness.app.browse.source = Source::Playlist("Liked".into());
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == 1);
    harness.click(Role::Button, "Remove from Liked");
    until(&mut harness, "Removed from Liked");
    wait(&mut harness, idle);
    harness.click(Role::Button, "Undo");
    until_called(&client, &mut harness, "undo -- Liked");
}

#[test]
fn hearts_are_beside_the_cover_and_in_the_details() {
    let (client, mut harness) = start_liked();
    answer(&client, "show", json!({"title": "One", "artist": "A", "file": "One.mp3"}));
    let rows = harness.all(Role::Row);
    harness.click_at(rows[0].center());
    press(&mut harness, "i");
    wait(&mut harness, |gui| gui.browse.details.value.is_some());
    assert_eq!(hearts(&harness, "Remove from Liked"), 3, "two rows and the details");
    harness.click(Role::Button, "Now playing");
    wait(&mut harness, |gui| !gui.words.is_new() && !gui.words.loading);
    assert_eq!(hearts(&harness, "Like"), 2, "below the cover and in the bar");
}

#[test]
fn what_cannot_be_liked_says_so() {
    let (client, mut harness) = start_liked();
    client.say(json!({"type": "player", "player": "vlc", "state": "playing", "title": "Radio"}));
    wait(&mut harness, |gui| gui.player.now.file.is_none());
    assert_eq!(hearts(&harness, "Like"), 0);
    press(&mut harness, "l");
    until(&mut harness, "This song is not in your library");
    client.say(json!({"type": "player", "player": null, "state": "stopped"}));
    wait(&mut harness, |gui| !gui.player.now.has_song());
    press(&mut harness, "l");
    until(&mut harness, "Nothing is playing");
    assert!(calls(&client).iter().all(|call| !call.starts_with("like")));
}

#[test]
fn a_preview_is_added_and_liked() {
    let (client, mut harness) = start_liked();
    let url = "https://music.youtube.com/watch?v=abcdefghijk";
    let song = json!({"artist": "New", "title": "Song", "url": url, "video_id": "abcdefghijk", "seed": "x"});
    answer(&client, "recommend last", json!({"recommendations": [song]}));
    harness.click(Role::Link, "Discover");
    until(&mut harness, "Song");
    client
        .say(json!({"type": "player", "player": "mpv", "state": "playing", "title": "Song", "artist": "New",
                      "url": url, "preview": true}));
    wait(&mut harness, |gui| gui.player.now.preview);
    harness.click(Role::Button, "Add and like");
    let called = until_called(&client, &mut harness, "").join("\n");
    assert!(called.contains("Liked") && !called.contains("like --"), "{called}");
}

#[test]
fn a_like_from_a_terminal_shows_at_once() {
    let (client, mut harness) = start_liked();
    answer(&client, "liked", json!({"playlist": "Liked", "files": ["Two.mp3"]}));
    client.say(json!({"type": "library", "playlists": ["Liked"]}));
    wait(&mut harness, |gui| gui.shared.likes.has("Two.mp3"));
    assert!(!harness.app.shared.likes.has("One.mp3"));
    assert_eq!(hearts(&harness, "Like"), 0, "the one in the bar is filled");
}

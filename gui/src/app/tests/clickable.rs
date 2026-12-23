//! Every cover and name of something that has a page, or that can be played, does something.

use cpui::Key;

use super::features::{answer, until, until_called};
use super::player::{queue, report};
use super::*;

/// Presses Tab until the keyboard is on `name`.
pub fn tab_to(harness: &mut Harness<Gui>, name: &str) {
    for _ in 0..80 {
        if harness.focused().is_some_and(|it| it.name() == Some(name)) {
            return;
        }
        harness.key(Key::Tab);
        harness.frame();
    }
    panic!("Tab never gets to {name}");
}

/// Waits for a command that begins with `line`, and returns it.
pub fn asked(client: &Fake, harness: &mut Harness<Gui>, line: &str) -> String {
    let mut lines = until_called(client, harness, line).into_iter().filter(|it| it.starts_with(line));
    let first = lines.next().unwrap();
    assert_eq!(lines.next(), None, "once");
    first
}

/// Now playing, with the songs of `list` in the player.
pub fn now_playing(list: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    report(&client, &mut harness, json!({}));
    answer(&client, "player queue", list);
    answer(&client, "player queue jump", json!({"player": "mpv", "state": "playing", "queue_version": 1}));
    harness.app.model.queue.tracks.reload();
    harness.click(Role::Button, "Now playing");
    until(&mut harness, "Next");
    wait(&mut harness, |gui| gui.queue.is_settled());
    calls(&client);
    (client, harness)
}

#[test]
fn next_on_now_playing_plays_that_song_now() {
    let twice = || queue(&["One", "Two", "One"], 1);
    let (client, mut harness) = now_playing(twice());
    let line = harness.get(Role::Button, "Play now: One").center();
    harness.move_to(line);
    harness.settle();
    picture(&harness, "next");
    harness.click(Role::Button, "Play now: One");
    assert_eq!(asked(&client, &mut harness, "player queue jump"), "player queue jump 7-3");

    let (client, mut harness) = now_playing(twice());
    tab_to(&mut harness, "Play now: One");
    harness.key(Key::Enter);
    assert_eq!(asked(&client, &mut harness, "player queue jump"), "player queue jump 7-3");

    // Shuffled: the one that comes is not the one below.
    let mut list = queue(&["One", "Two", "Three", "Four"], 1);
    for (row, turn) in [(0, 2), (2, 3), (3, 1)] {
        list[row]["turn"] = turn.into();
    }
    let (client, mut harness) = now_playing(list);
    harness.click(Role::Button, "Play now: Four");
    assert_eq!(asked(&client, &mut harness, "player queue jump"), "player queue jump 7-4");
}

#[test]
fn next_with_one_song_on_repeat_is_that_song() {
    let (client, mut harness) = now_playing(queue(&["One", "Two", "One"], 1));
    report(&client, &mut harness, json!({"repeat": "one"}));
    calls(&client);
    harness.click(Role::Button, "Play now: Two");
    assert_eq!(asked(&client, &mut harness, "player queue jump"), "player queue jump 7-2");
}

#[test]
fn next_has_the_menu_of_the_queue_and_links_to_its_artists() {
    let mut list = queue(&["One", "Two", "Three"], 1);
    list[2]["artist"] = "A, B".into();
    list[2]["artists"] = json!(["A", "B"]);
    let (client, mut harness) = now_playing(list.clone());
    harness.secondary_click(Role::Button, "Play now: Three");
    harness.settle();
    assert!(harness.find(Role::MenuItem, "Remove from the queue").is_some());
    assert!(harness.find(Role::MenuItem, "Stop").is_none(), "not the menu of what plays too");
    harness.click(Role::MenuItem, "Remove from the queue");
    assert_eq!(asked(&client, &mut harness, "player queue remove"), "player queue remove 7-3");

    let (client, mut harness) = now_playing(list);
    harness.click(Role::Link, "B");
    wait(&mut harness, |gui| gui.browse.source == Source::Artist("B".into()));
    assert!(calls(&client).iter().all(|line| !line.starts_with("player")), "nothing else plays");
}

#[test]
fn next_that_is_not_in_the_library_plays_but_its_artist_has_no_page() {
    let mut list = queue(&["One", "Two", "Stream"], 1);
    (list[2]["file"], list[2]["artist"]) = (Value::Null, "Far".into());
    let (client, mut harness) = now_playing(list);
    assert!(harness.find(Role::Link, "Far").is_none());
    harness.click(Role::Button, "Play now: Stream");
    assert_eq!(asked(&client, &mut harness, "player queue jump"), "player queue jump 7-3");
}

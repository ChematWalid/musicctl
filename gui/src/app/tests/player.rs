//! The modes of the player and what plays next, through the window.

use cpui::Key;

use super::features::{answer, until, until_called};
use super::*;
use crate::state::client::Shuffle;

/// What the player says while the second of three songs plays, with `more` of it.
fn status(more: Value) -> Value {
    let mut now = json!({"player": "mpv", "state": "playing", "title": "Two", "file": "Two.mp3",
        "position": 1.0, "duration": 200.0, "volume": 40, "can_seek": true, "has_next": true,
        "muted": false, "shuffle": "off", "shuffle_modes": ["off", "on", "smart", "later"],
        "repeat": "off", "queue_version": 1});
    now.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
    now
}

pub fn report(client: &Fake, harness: &mut Harness<Gui>, more: Value) {
    let mut now = status(more);
    answer(client, "player", now.clone());
    answer(client, "player queue", queue(&["One", "Two", "One"], 1));
    now["type"] = "player".into();
    let position = harness.app.player.now.position.unwrap_or_default() + 1.0;
    now["position"] = position.into();
    client.say(now);
    wait(harness, |gui| gui.player.now.position == Some(position));
}

/// The list "Mix" with these songs, of which the one at `current` plays and the next was added.
pub fn queue(titles: &[&str], current: usize) -> Value {
    let row = |(i, title): (usize, &&str)| {
        json!({"position": i + 1, "id": format!("7-{}", i + 1), "file": format!("{title}.mp3"),
               "label": format!("A - {title}"), "artist": "A", "title": title, "duration": 60,
               "current": i == current, "turn": i.checked_sub(current), "added": i == current + 1, "source": "Mix"})
    };
    titles.iter().enumerate().map(row).collect()
}

pub fn start_playing(more: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    report(&client, &mut harness, more);
    calls(&client);
    (client, harness)
}

/// Opens what plays next, with the songs of `list`.
pub fn open_queue(client: &Fake, harness: &mut Harness<Gui>, list: Value) {
    answer(client, "player queue", list);
    for change in ["jump", "remove", "move", "clear", "undo"] {
        answer(client, &format!("player queue {change}"), status(json!({})));
    }
    harness.click(Role::Button, "Up next");
    wait(harness, |gui| gui.queue.is_settled());
    calls(client);
}

fn is_off(harness: &Harness<Gui>, name: &str) -> bool {
    harness.get(Role::Button, name).node.is_disabled()
}

/// The titles in the list of what plays next, with its headings.
fn rows(harness: &Harness<Gui>) -> usize {
    harness.all(Role::Row).len()
}

/// When the player does something else, that is what counts.
#[test]
fn shuffle_and_repeat_go_to_the_next_mode_and_show_it_at_once() {
    let (client, mut harness) = start_playing(json!({}));
    let tip = harness.get(Role::Button, "Shuffle is off").node.description().map(str::to_owned);
    assert_eq!(tip.as_deref(), Some("Shuffle is off. Click to shuffle (S)"));
    answer(&client, "player", status(json!({"shuffle": "on"})));
    harness.click(Role::Button, "Shuffle is off");
    harness.frame();
    assert!(harness.find(Role::Button, "Shuffle is on").is_some(), "before the answer");
    assert_eq!(until_called(&client, &mut harness, "player shuffle"), ["player shuffle on"]);
    harness.click(Role::Button, "Shuffle is on");
    assert_eq!(until_called(&client, &mut harness, "player shuffle"), ["player shuffle smart"]);
    wait(&mut harness, |gui| gui.player.now.shuffle == Some(crate::state::client::Shuffle::On));

    harness.click(Role::Button, "Repeat is off");
    assert_eq!(until_called(&client, &mut harness, "player repeat"), ["player repeat all"]);
    harness.secondary_click(Role::Button, "Repeat is off");
    harness.click(Role::MenuItemCheckBox, "Repeat this song");
    assert_eq!(until_called(&client, &mut harness, "player repeat"), ["player repeat one"]);
    let side = harness.get(Role::Button, "Repeat is off").rect();
    assert!(side.w >= size::HIT && side.h >= size::HIT, "{side:?}");
}

#[test]
fn a_mode_that_the_player_refused_is_not_shown() {
    let (client, mut harness) = start_playing(json!({}));
    let error = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "TarabError", "message": "mpv did not react.", "exit_code": 1}});
    answer(&client, "player status", status(json!({})));
    client.answers.lock().unwrap().insert(0, ("player shuffle".into(), error));
    harness.click(Role::Button, "Shuffle is off");
    until(&mut harness, "mpv did not react.");
    wait(&mut harness, |gui| gui.player.now.shuffle == Some(crate::state::client::Shuffle::Off));
}

/// Only mpv has a smart order.
#[test]
fn modes_that_a_player_does_not_have_do_not_break_the_bar() {
    let (client, mut harness) = start_playing(
        json!({"player": "vlc", "muted": null, "shuffle": "on", "shuffle_modes": ["off", "on"], "repeat": "backwards"}),
    );
    harness.click(Role::Button, "Shuffle is on");
    assert_eq!(until_called(&client, &mut harness, "player shuffle"), ["player shuffle off"]);
    harness.click(Role::Button, "Repeat mode");
    assert_eq!(until_called(&client, &mut harness, "player repeat"), ["player repeat off"]);
    assert!(is_off(&harness, "Mute"));
    report(
        &client,
        &mut harness,
        json!({"player": "cliamp", "shuffle": null, "shuffle_modes": [], "repeat": null}),
    );
    assert!(is_off(&harness, "Shuffle mode") && is_off(&harness, "Repeat mode"));
}

#[test]
fn mute_keeps_the_volume() {
    let (client, mut harness) = start_playing(json!({}));
    answer(&client, "player mute", status(json!({"muted": true})));
    harness.click(Role::Button, "Mute");
    assert_eq!(until_called(&client, &mut harness, "player mute"), ["player mute on"]);
    let slider = |harness: &Harness<Gui>| harness.get(Role::Slider, "Volume").node.numeric_value();
    assert_eq!(slider(&harness), Some(40.0));
    answer(&client, "player mute", status(json!({})));
    harness.click(Role::Button, "Unmute");
    assert_eq!(until_called(&client, &mut harness, "player mute"), ["player mute off"]);
    assert_eq!(slider(&harness), Some(40.0));
}

#[test]
fn the_wheel_over_the_volume_changes_it_once() {
    let (client, mut harness) = start_playing(json!({}));
    let slider = harness.get(Role::Slider, "Volume").center();
    harness.move_to(slider);
    harness.scroll_at(slider, 0.0, -20.0);
    harness.scroll_at(slider, 0.0, -30.0);
    harness.frame();
    assert_eq!(harness.get(Role::Slider, "Volume").node.numeric_value(), Some(50.0));
    assert!(calls(&client).is_empty(), "it still turns");
    harness.advance(Duration::from_millis(400));
    assert_eq!(until_called(&client, &mut harness, "player volume"), ["player volume 50"]);
}

#[test]
fn the_saved_volume_and_modes_show_while_the_last_song_waits() {
    let (client, mut harness) = start();
    let last = json!({"player": null, "state": "stopped", "queue_version": null, "shuffle": "smart"});
    answer(&client, "player last", status(last));
    client.say(json!({"type": "player", "player": null, "state": "stopped"}));
    wait(&mut harness, |gui| gui.player.now.has_song());
    let slider = harness.get(Role::Slider, "Volume").node;
    assert_eq!((slider.numeric_value(), slider.is_disabled()), (Some(40.0), true));
    harness.click(Role::Button, "Smart shuffle is on");
    assert_eq!(until_called(&client, &mut harness, "player shuffle"), ["player shuffle off"]);
    harness.click(Role::Button, "Up next");
    until(&mut harness, "is shown once it plays");
}

#[test]
fn modes_changed_elsewhere_show_while_no_song_is_known() {
    let (client, mut harness) = start();
    answer(&client, "player last", json!(null));
    client.say(json!({"type": "player", "player": null, "state": "stopped", "volume": 30,
        "shuffle": "smart", "shuffle_modes": ["off", "on", "smart"], "repeat": "all"}));
    wait(&mut harness, |gui| gui.player.now.shuffle == Some(Shuffle::Smart));
    assert_eq!(harness.app.player.now.volume, Some(30.0));
}

/// The press is left of the sides, below the end of the seek bar.
#[test]
fn stop_is_in_the_menu_of_the_player_bar() {
    let (client, mut harness) = start_playing(json!({}));
    assert!(harness.find(Role::Button, "Stop").is_none());
    harness.secondary_click(Role::Button, "Pause");
    harness.click(Role::MenuItem, "Stop");
    assert_eq!(until_called(&client, &mut harness, "player stop"), ["player stop"]);
    let bar = harness.get(Role::Button, "Pause").center();
    harness.secondary_click_at((bar.0 - 300.0, bar.1 - 20.0));
    harness.click(Role::MenuItem, "Stop");
    until_called(&client, &mut harness, "player stop");
}

#[test]
fn the_bar_has_room_for_all_in_the_smallest_window() {
    let (_, mut harness) = start_playing(json!({}));
    harness.resize(size::WINDOW_MIN.0, size::WINDOW_MIN.1);
    harness.settle();
    let names = ["Shuffle is off", "Previous", "Pause", "Next", "Repeat is off", "Up next", "Mute"];
    let rects: Vec<_> = names.iter().map(|name| harness.get(Role::Button, name).rect()).collect();
    for (pair, name) in rects.windows(2).zip(names) {
        assert!(pair[0].right() <= pair[1].x, "{name} is under the next one: {pair:?}");
    }
    let slider = harness.get(Role::Slider, "Volume").rect();
    assert!(slider.x >= rects[6].right() - 1.0 && slider.right() <= size::WINDOW_MIN.0);
}

/// The song that plays is the second of the same title: the place counts.
#[test]
fn the_queue_is_read_again_when_it_is_another_one() {
    let (client, mut harness) = start_playing(json!({}));
    open_queue(&client, &mut harness, queue(&["One", "Two", "One"], 1));
    assert!(shows(&harness, "Next in the queue"));
    assert_eq!(rows(&harness), 4);
    assert_eq!(harness.app.queue.next(None).map(|track| track.id.as_str()), Some("7-3"));
    let list = queue(&["One", "Two", "New", "Last"], 1);
    report(&client, &mut harness, json!({"queue_version": 1}));
    assert!(!calls(&client).contains(&"player queue".into()), "it is the same");
    report(&client, &mut harness, json!({"queue_version": 2}));
    answer(&client, "player queue", list);
    report(&client, &mut harness, json!({"queue_version": 3}));
    answer(&client, "player queue", queue(&["One", "Two", "New", "Last"], 1));
    harness.app.queue.tracks.reload();
    until(&mut harness, "Next from “Mix”");
    assert_eq!(rows(&harness), 6);
}

/// The rows 0, 2 and 4 are headings.
#[test]
fn songs_are_played_moved_and_taken_out_by_their_id() {
    let (client, mut harness) = start_playing(json!({}));
    open_queue(&client, &mut harness, queue(&["One", "Two", "Three", "Four", "Five"], 1));
    let ready = |gui: &Gui| gui.queue.is_settled();
    let at = |harness: &Harness<Gui>, row: usize| harness.all(Role::Row)[row].center();
    harness.click_at(at(&harness, 5));
    harness.settle();
    harness.key(Key::Delete);
    assert_eq!(until_called(&client, &mut harness, "player queue remove")[0], "player queue remove 7-4");
    until(&mut harness, "Removed “Four” from Up next");
    harness.click(Role::Button, "Undo");
    until_called(&client, &mut harness, "player queue undo");
    wait(&mut harness, ready);
    harness.click_at(at(&harness, 5));
    harness.settle();
    harness.key(Key::Enter);
    assert_eq!(until_called(&client, &mut harness, "player queue jump")[0], "player queue jump 7-4");
    wait(&mut harness, ready);
    harness.click(Role::Button, "Clear");
    until_called(&client, &mut harness, "player queue clear");
}

#[test]
fn the_arrows_pass_over_headings_and_the_menu_has_the_actions() {
    let (client, mut harness) = start_playing(json!({}));
    open_queue(&client, &mut harness, queue(&["One", "Two", "Three", "Four"], 1));
    let first = harness.all(Role::Row)[1].center();
    harness.click_at(first);
    harness.settle();
    harness.key(Key::Down);
    harness.settle();
    harness.key(Key::Down);
    harness.settle();
    harness.key(Key::Enter);
    assert_eq!(until_called(&client, &mut harness, "player queue jump")[0], "player queue jump 7-4");
    wait(&mut harness, |gui| gui.queue.is_settled());
    harness.secondary_click_at(harness.all(Role::Row)[3].center());
    harness.settle();
    assert!(harness.get(Role::MenuItem, "Move up").node.is_disabled());
    harness.click(Role::MenuItem, "Move down");
    assert_eq!(until_called(&client, &mut harness, "player queue move")[0], "player queue move 7-3 4");
}

#[test]
fn a_song_is_dragged_to_another_place() {
    let (client, mut harness) = start_playing(json!({}));
    open_queue(&client, &mut harness, queue(&["One", "Two", "Three", "Four", "Five"], 1));
    let from = harness.get(Role::Button, "Drag Five").center();
    let to = harness.all(Role::Row)[3].rect();
    harness.press_at(from);
    harness.move_to((from.0, from.1 - 30.0));
    harness.frame();
    for _ in 0..3 {
        harness.move_to((to.x + 120.0, to.y + 14.0));
        harness.frame();
    }
    harness.release_at((to.x + 120.0, to.y + 14.0));
    assert_eq!(until_called(&client, &mut harness, "player queue move")[0], "player queue move 7-5 3");
}

#[test]
fn a_song_that_is_gone_from_the_queue_does_nothing() {
    let (client, mut harness) = start_playing(json!({}));
    open_queue(&client, &mut harness, queue(&["One", "Two", "Three"], 1));
    let error = json!({"ok": false, "data": null, "meta": {"warnings": []}, "error":
        {"type": "UsageError", "message": "That song is not in the queue any more.", "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("player queue jump".into(), error));
    answer(&client, "player queue", queue(&["One", "Two"], 1));
    let jump = client.answers.lock().unwrap().remove(1);
    client.answers.lock().unwrap().insert(0, jump);
    let row = harness.all(Role::Row)[3].center();
    harness.click_at(row);
    harness.settle();
    harness.key(Key::Enter);
    until(&mut harness, "not in the queue any more");
    until(&mut harness, "Nothing comes after this song.");
    assert_eq!(harness.app.player.now.title.as_deref(), Some("Two"));
    calls(&client);
    harness.click(Role::Button, "Play your library");
    let lines = until_called(&client, &mut harness, "query");
    assert_eq!(lines[0], "query -- library | play --background");
}

/// When nothing played, it plays, and belongs to this window.
#[test]
fn songs_are_added_without_stopping_the_music() {
    let (client, mut harness) = start_playing(json!({}));
    let added = json!({"actions": [{"action": "play", "queued": 1}]});
    answer(&client, "query", added);
    choose(&mut harness, 1, "Play next");
    let lines = until_called(&client, &mut harness, "query");
    assert!(lines[0].contains("Two") && lines[0].ends_with("| play --background --next"), "{lines:?}");
    until(&mut harness, "Playing next: Two");
    assert!(!lines.iter().any(|line| line.starts_with("own")), "it is not another player");
    harness.click(Role::Button, "Undo");
    until_called(&client, &mut harness, "player queue undo");
    choose(&mut harness, 0, "Add to the queue");
    let lines = until_called(&client, &mut harness, "query");
    assert!(lines[0].ends_with("| play --background --queue"), "{lines:?}");
    until(&mut harness, "Added to the queue: One");

    answer(&client, "query", json!({"actions": [{"action": "play", "player": "mpv"}]}));
    choose(&mut harness, 0, "Play next");
    until_called(&client, &mut harness, "own mpv");
}

#[test]
fn shuffle_above_the_list_turns_the_mode_on() {
    let (client, mut harness) = start();
    harness.click(Role::Button, "Shuffle");
    assert_eq!(until_called(&client, &mut harness, "play")[0], "play --background --shuffle=on -- Mix");
    harness.click(Role::Link, "Library");
    wait(&mut harness, |gui| idle(gui) && gui.browse.source == Source::Library);
    harness.click(Role::Button, "Shuffle");
    let lines = until_called(&client, &mut harness, "query");
    assert_eq!(lines[0], "query -- library | sort artist | play --background --shuffle=on");
}

#[test]
fn an_answer_that_an_event_overtook_does_not_bring_the_song_before_back() {
    let (client, mut harness) = start();
    play(&client, &mut harness, "Song.mp3", 1.0);
    let paused =
        |file: &str, at: f64| json!({"player": "mpv", "state": "paused", "file": file, "position": at});
    answer(&client, "player pause", paused("Song.mp3", 1.0));
    *client.held.lock().unwrap() = Some("player pause".into());
    harness.click(Role::Button, "Pause");
    play(&client, &mut harness, "Next.mp3", 3.0);
    answer(&client, "player status", paused("Next.mp3", 7.0));
    *client.held.lock().unwrap() = None;
    wait(&mut harness, |gui| gui.player.now.position != Some(3.0));
    let now = &harness.app.player.now;
    assert_eq!((now.file.as_deref(), now.position), (Some("Next.mp3"), Some(7.0)));
}

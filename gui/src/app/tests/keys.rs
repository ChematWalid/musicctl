//! What the keys do, wherever the keyboard is.

use cpui::{Key, Shortcut};

use super::features::{answer, until_called};
use super::*;
use crate::state::client::State;

fn paused(now: &Value) -> Value {
    let mut now = now.clone();
    now["state"] = "paused".into();
    now
}

/// A window in which a song plays.
fn start_playing() -> (Arc<Fake>, Harness<Gui>) {
    let (client, harness) = start();
    let mut now = json!({"player": "mpv", "state": "playing", "title": "One", "artist": "A", "file": "One.mp3",
        "position": 60.0, "duration": 200.0, "volume": 50.0, "muted": false, "can_seek": true,
        "shuffle": "off", "shuffle_modes": ["off", "on", "smart"], "repeat": "off"});
    answer(&client, "player", now.clone());
    answer(&client, "player pause", paused(&now));
    now["type"] = "player".into();
    client.say(now);
    (client, harness)
}

fn ready(harness: &mut Harness<Gui>) {
    wait(harness, |gui| gui.player.now.player.is_some());
}

pub fn press(harness: &mut Harness<Gui>, key: &str) {
    harness.shortcut(Shortcut::parse(key).unwrap());
    harness.settle();
}

/// Waits long enough that the next Space is another one, and forgets what was called.
fn rest(client: &Fake, harness: &mut Harness<Gui>) {
    harness.advance(Duration::from_secs(1));
    wait(harness, |_| true);
    calls(client);
}

/// A command that did not come by then does not come.
const LATEST: Duration = Duration::from_millis(1500);

/// How often the music was paused, or went on, since the last time.
fn toggles(client: &Fake, harness: &mut Harness<Gui>) -> usize {
    let is_toggle = |line: &String| ["player pause", "player resume"].contains(&line.as_str());
    let begun = Instant::now();
    while begun.elapsed() < LATEST && !client.calls.lock().unwrap().iter().any(is_toggle) {
        std::thread::sleep(Duration::from_millis(5));
    }
    std::thread::sleep(Duration::from_millis(60));
    harness.frame();
    calls(client).iter().filter(|line| is_toggle(line)).count()
}

/// Enter still uses it.
#[test]
fn space_pauses_wherever_the_keyboard_is() {
    let (client, mut harness) = start_playing();
    ready(&mut harness);
    rest(&client, &mut harness);
    press(&mut harness, "space");
    assert_eq!(toggles(&client, &mut harness), 1, "nothing has the keyboard");

    let row = harness.all(Role::Row)[1].center();
    harness.click_at(row);
    rest(&client, &mut harness);
    press(&mut harness, "space");
    assert_eq!(toggles(&client, &mut harness), 1, "a row");
    assert!(harness.app.browse.selection.iter().eq([&1]));

    for (role, name) in [(Role::Link, "Playlists"), (Role::Button, "Shuffle is off")] {
        while harness.focused().and_then(|it| it.name().map(str::to_owned)).as_deref() != Some(name) {
            harness.key(Key::Tab);
        }
        rest(&client, &mut harness);
        press(&mut harness, "space");
        assert_eq!(toggles(&client, &mut harness), 1, "{role:?} {name}");
        assert!(harness.app.page == Page::Tracks, "it was not used");
    }
    press(&mut harness, "enter");
    until_called(&client, &mut harness, "player shuffle on");
}

#[test]
fn a_space_that_is_typed_or_belongs_to_a_dialog_or_menu_pauses_nothing() {
    let (client, mut harness) = start_playing();
    ready(&mut harness);
    harness.click(Role::TextInput, "Search");
    harness.type_text("a");
    rest(&client, &mut harness);
    press(&mut harness, "space");
    press(&mut harness, "m");
    assert_eq!(harness.app.search.typed, "a m");
    assert_eq!(toggles(&client, &mut harness), 0);
    press(&mut harness, "escape");
    assert_eq!(harness.app.search.typed, "");
    wait(&mut harness, idle);

    choose_move(&mut harness, 1, "Move to position…");
    rest(&client, &mut harness);
    press(&mut harness, "space");
    assert_eq!(toggles(&client, &mut harness), 0, "a dialog");
    if harness.find(Role::Button, "Cancel").is_some() {
        harness.click(Role::Button, "Cancel");
    }
    harness.settle();
    harness.secondary_click_at(harness.all(Role::Row)[1].center());
    harness.settle();
    assert!(!harness.all(Role::MenuItem).is_empty());
    rest(&client, &mut harness);
    press(&mut harness, "space");
    assert_eq!(toggles(&client, &mut harness), 0, "a menu");
}

#[test]
fn a_space_that_is_held_pauses_once() {
    let (_, mut harness) = start_playing();
    ready(&mut harness);
    for repeats in [0, 1, 2, 3, 20] {
        harness.app.player.now.state = State::Playing;
        harness.advance(Duration::from_secs(1));
        press(&mut harness, "space");
        harness.advance(Duration::from_millis(500));
        for _ in 0..repeats {
            press(&mut harness, "space");
            harness.advance(Duration::from_millis(30));
        }
        let expected = if repeats == 1 { State::Playing } else { State::Paused };
        assert_eq!(harness.app.player.now.state, expected, "{repeats} repeats");
    }
}

#[test]
fn every_tap_of_space_counts_however_quick() {
    let (client, mut harness) = start_playing();
    ready(&mut harness);
    for pause in [120, 200, 400, 690] {
        harness.advance(Duration::from_secs(1));
        for expected in [State::Paused, State::Playing, State::Paused, State::Playing] {
            harness.advance(Duration::from_millis(pause));
            harness.key(Key::Space);
            assert_eq!(harness.app.player.now.state, expected, "at once, {pause} ms apart");
        }
        wait(&mut harness, |gui| !gui.shared.controls.is_waiting());
        assert_eq!(harness.app.player.now.state, State::Playing, "also when the player has answered");
    }
    assert_eq!(calls(&client).last().unwrap(), "player resume");
}

#[test]
fn what_the_player_said_before_a_press_does_not_undo_it() {
    let (client, mut harness) = start_playing();
    ready(&mut harness);
    *client.held.lock().unwrap() = Some("player pause".into());
    press(&mut harness, "space");
    let mut old = client.result("player volume")["data"].clone();
    answer(&client, "player status", paused(&old));
    old["type"] = "player".into();
    client.say(old);
    std::thread::sleep(Duration::from_millis(60));
    harness.frame();
    assert_eq!(harness.app.player.now.state, State::Paused);
    *client.held.lock().unwrap() = None;
    wait(&mut harness, |gui| !gui.shared.controls.is_waiting());
    assert_eq!(harness.app.player.now.state, State::Paused);
}

#[test]
fn on_a_form_space_is_for_the_box_that_has_the_keyboard() {
    let (client, mut harness) = start_playing();
    ready(&mut harness);
    harness.click(Role::Link, "Settings");
    harness.settle();
    harness.app.page = Page::Query;
    harness.frame();
    rest(&client, &mut harness);
    while harness.focused().and_then(|it| it.name().map(str::to_owned)).as_deref() != Some("Examples") {
        harness.key(Key::Tab);
    }
    press(&mut harness, "space");
    assert_eq!(toggles(&client, &mut harness), 0);
    assert!(!harness.all(Role::MenuItem).is_empty(), "the button was used");
}

/// That is so with a row, too, which would take the arrows.
#[test]
fn every_key_of_the_player_asks_for_its_command_once() {
    let (client, mut harness) = start_playing();
    ready(&mut harness);
    harness.click_at(harness.all(Role::Row)[1].center());
    for (key, command) in [
        ("mod-right", "player next"),
        ("mod-left", "player previous"),
        ("shift-right", "player seek 7"),
        ("shift-left", "player seek 5"),
        ("mod-up", "player volume 55"),
        ("mod-down", "player volume 45"),
        ("m", "player mute on"),
        ("s", "player shuffle on"),
        ("r", "player repeat all"),
        ("mod-.", "player stop"),
        ("mod-p", "player pause"),
    ] {
        rest(&client, &mut harness);
        press(&mut harness, key);
        let lines = until_called(&client, &mut harness, command);
        assert_eq!(lines.len(), 1, "{key}: {lines:?}");
    }
    assert!(harness.app.browse.selection.iter().eq([&1]), "the row stayed");
}

/// Escape first closes the menu of the filter.
#[test]
fn escape_goes_back_one_step_at_a_time() {
    let (_, mut harness) = start();
    filter_by(&mut harness, "artist~a");
    wait(&mut harness, |gui| idle(gui) && !gui.browse.applied_filter.is_empty());
    press(&mut harness, "escape");
    harness.click_at(harness.all(Role::Row)[1].center());
    press(&mut harness, "mod-a");
    assert_eq!(harness.app.browse.selection.len(), 3);
    press(&mut harness, "escape");
    assert!(harness.app.browse.selection.is_empty() && !harness.app.browse.applied_filter.is_empty());
    press(&mut harness, "escape");
    wait(&mut harness, |gui| idle(gui) && gui.browse.applied_filter.is_empty());
}

#[test]
fn lists_have_keys_for_their_songs() {
    let (client, mut harness) = start();
    harness.click_at(harness.all(Role::Row)[1].center());
    press(&mut harness, "mod-space");
    assert!(harness.app.browse.selection.is_empty());
    press(&mut harness, "mod-space");
    assert!(harness.app.browse.selection.iter().eq([&1]));
    press(&mut harness, "delete");
    until_called(&client, &mut harness, "playlist drop -- Mix 2");
    wait(&mut harness, idle);
    press(&mut harness, "f2");
    assert!(harness.find(Role::Button, "Rename").is_some());
}

#[test]
fn the_help_lists_the_keys() {
    let (_, mut harness) = start();
    for key in ["f1", "?", "shift-/"] {
        press(&mut harness, key);
        assert!(harness.find(Role::Heading, "Playback").is_some(), "{key}");
        assert!(harness.all(Role::Label).iter().any(|it| it.node.value() == Some("Ctrl+Right")));
        press(&mut harness, "escape");
        harness.settle();
        assert!(harness.find(Role::Heading, "Playback").is_none());
    }
}

#[test]
fn the_help_is_in_the_middle_and_all_of_it_is_seen() {
    for (width, height, fits) in [(1200.0, 760.0, true), (size::WINDOW_MIN.0, size::WINDOW_MIN.1, false)] {
        let (_, mut harness) = start();
        harness.resize(width, height);
        press(&mut harness, "?");
        harness.advance(Duration::from_secs(1));
        harness.settle();
        let dialog = harness.get(Role::Dialog, "Keyboard shortcuts").rect();
        let (left, right) = (dialog.x, width - dialog.right());
        assert!((left - right).abs() <= 1.0 && left >= 16.0, "{width}: {dialog:?}");
        let (top, bottom) = (dialog.y, height - dialog.bottom());
        assert!((top - bottom).abs() <= 1.0 && top >= 15.0, "{height}: {dialog:?}");
        let keys = harness.all(Role::Label).into_iter().map(|it| it.rect());
        let keys: Vec<_> = keys.filter(|it| it.x >= dialog.x && it.right() <= dialog.right()).collect();
        let far = keys.iter().map(|it| it.right()).fold(0.0, f32::max);
        assert!(dialog.right() - far >= 12.0, "the scrollbar has room: {far} in {dialog:?}");
        for line in crate::nav::KEYS {
            assert!(shows(&harness, line.about), "{}", line.about);
        }
        if fits {
            let low = keys.iter().map(|it| it.bottom()).fold(0.0, f32::max);
            assert!(low <= dialog.bottom(), "nothing to scroll: {low} in {dialog:?}");
        }
    }
}

#[test]
fn space_plays_the_library_when_nothing_was_played_yet() {
    let (client, mut harness) = start();
    press(&mut harness, "space");
    let lines = until_called(&client, &mut harness, "query");
    assert_eq!(lines[0], "query -- library | play --background");
}

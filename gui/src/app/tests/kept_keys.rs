//! Keys belong to what is in front, and the keyboard stays where it was when something goes.

use cpui::{Key, Shortcut};

use super::changed_meanwhile::run;
use super::features::{answer, until, until_called};
use super::player::{queue, report};
use super::*;

fn play_something(client: &Fake, harness: &mut Harness<Gui>) {
    report(client, harness, json!({"title": "One", "file": "One.mp3", "artist": "A"}));
    calls(client);
}

#[test]
fn space_uses_the_button_of_a_dialog_and_not_the_player() {
    let (client, mut harness) = start();
    play_something(&client, &mut harness);
    let old = json!({"id": "7", "until": "2026-12-01T14:03:05+01:00", "tracks": 7, "change": ""});
    answer(&client, "undo --list -- Mix", json!({"playlist": "Mix", "versions": [old]}));
    harness.secondary_click(Role::Link, "Mix");
    harness.click(Role::MenuItem, "Earlier versions…");
    until(&mut harness, "Until Tuesday 1 December, 14:03");
    harness.settle();
    for _ in 0..5 {
        if harness.focused().is_some_and(|it| it.name().unwrap_or_default().starts_with("Go back to the")) {
            break;
        }
        harness.key(Key::Tab);
    }
    harness.key(Key::Space);
    let lines = until_called(&client, &mut harness, "undo");
    assert!(!lines.iter().any(|line| line.starts_with("player")), "{lines:?}");
}

#[test]
fn back_does_not_change_the_page_behind_a_dialog() {
    let (_, mut harness) = start();
    harness.click(Role::Link, "Home");
    harness.settle();
    run(&mut harness, |model, ui| model.shared.create_playlist(ui));
    harness.settle();
    harness.shortcut(Shortcut::parse("alt-left").unwrap());
    harness.settle();
    assert_eq!(harness.app.page, Page::Home);
    harness.key(Key::Escape);
    harness.settle();
    harness.shortcut(Shortcut::parse("alt-left").unwrap());
    assert_eq!(harness.app.page, Page::Tracks);
}

#[test]
fn arrows_in_a_dialog_do_not_turn_the_chapters_of_the_year() {
    let review = serde_json::from_str(include_str!("year.json")).unwrap();
    let (_, mut harness) = super::year::year_with(Setup::new(), review);
    run(&mut harness, |model, ui| model.shared.create_playlist(ui));
    harness.settle();
    harness.type_text("ac");
    harness.key(Key::Left);
    harness.type_text("b");
    harness.settle();
    assert_eq!(harness.app.model.year.open(), 0);
    assert_eq!(harness.app.shared.questions.prompt.as_ref().unwrap().value, "abc");
}

#[test]
fn delete_takes_one_song_after_the_other_out_of_the_queue() {
    let (client, mut harness) = start();
    play_something(&client, &mut harness);
    answer(&client, "player queue", queue(&["One", "Two", "Three", "Four"], 0));
    harness.app.queue.tracks.reload();
    harness.click(Role::Button, "Up next");
    until(&mut harness, "Three");
    harness.settle();
    let row = harness.all(Role::Label).into_iter().find(|it| it.name() == Some("Three")).unwrap().center();
    harness.click_at(row);
    harness.settle();
    harness.key(Key::Delete);
    let is_asked = |harness: &mut Harness<Gui>, line: &str| {
        let lines = until_called(&client, harness, "player queue remove");
        assert!(lines.contains(&line.to_owned()), "{lines:?}");
    };
    is_asked(&mut harness, "player queue remove 7-3");
    let mut left = queue(&["One", "Two", "Three", "Four"], 0);
    left.as_array_mut().unwrap().remove(2);
    answer(&client, "player queue", left);
    harness.app.queue.tracks.reload();
    wait(&mut harness, |gui| gui.queue.is_settled());
    harness.settle();
    harness.key(Key::Delete);
    is_asked(&mut harness, "player queue remove 7-4");
}

#[test]
fn left_moves_in_the_words_that_find_a_playlist() {
    let (_, mut harness) = start();
    run(&mut harness, |model, _| {
        let known = model.shared.playlists.value.as_mut().unwrap();
        known.extend(
            (0..12)
                .map(|i| crate::state::library::Playlist { name: format!("List {i}"), ..Default::default() }),
        );
    });
    choose(&mut harness, 0, "Add to");
    harness.settle();
    harness.click(Role::TextInput, "Find");
    harness.type_text("lst 7");
    for _ in 0..4 {
        harness.key(Key::Left);
    }
    harness.type_text("i");
    harness.settle();
    assert!(harness.find(Role::MenuItem, "List 7").is_some());
    assert!(harness.find(Role::MenuItem, "List 8").is_none());
}

/// The pointer rests where the menu was opened: only the keyboard is used.
#[test]
fn a_pointer_that_rests_does_not_close_what_the_keyboard_opened() {
    let (_, mut harness) = start();
    choose(&mut harness, 0, "Add to");
    harness.settle();
    harness.key(Key::Escape);
    harness.settle();
    assert!(harness.find(Role::MenuItem, "New playlist…").is_none(), "it opened again");
    harness.move_to(harness.get(Role::MenuItem, "Like").center());
    harness.settle();
    while harness.focused().and_then(|it| it.name().map(str::to_owned)).as_deref() != Some("Add to") {
        harness.key(Key::Down);
    }
    harness.key(Key::Right);
    for _ in 0..4 {
        harness.advance(Duration::from_millis(200));
    }
    assert!(harness.find(Role::MenuItem, "New playlist…").is_some());
}

#[test]
fn tab_goes_past_the_handles_that_only_the_pointer_can_use() {
    let (_, mut harness) = start();
    assert!(harness.find(Role::Button, "Drag Two").is_some());
    for _ in 0..60 {
        harness.key(Key::Tab);
        let name = harness.focused().and_then(|it| it.name().map(str::to_owned)).unwrap_or_default();
        assert!(!name.starts_with("Drag "), "{name}");
    }
}

#[test]
fn a_song_of_no_length_cannot_be_skipped_in() {
    let (client, mut harness) = start();
    client.say(json!({"type": "player", "player": "mpv", "state": "playing", "title": "Radio",
                      "position": 1.0, "duration": -1.0, "can_seek": true}));
    wait(&mut harness, |gui| gui.player.now.duration == Some(-1.0));
    harness.shortcut(Shortcut::parse("shift-right").unwrap());
    harness.settle();
    assert!(calls(&client).is_empty());
}

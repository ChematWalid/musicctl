//! What was typed or chosen is still there after a detour, an error or a second click.

use cpui::{App, Key, Shortcut, Window as WindowId};

use super::features::{answer, start_smart, until, until_called};
use super::player::{queue, report};
use super::settings::{open_group, options};
use super::suggestions::{hold, job};
use super::*;
use crate::state::smart::Rule;

const SIZE: &str = "Songs in each";

fn refuse(client: &Fake, line: &str, why: &str) {
    let error = json!({"type": "UsageError", "message": why, "exit_code": 2});
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []}, "error": error});
    client.answers.lock().unwrap().insert(0, (line.into(), refused));
}

fn write(harness: &mut Harness<Gui>, words: &str) {
    harness.shortcut(Shortcut::command('a'));
    for letter in words.chars() {
        harness.type_text(&letter.to_string());
        harness.settle();
    }
}

fn settings() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "config options", options(&[]));
    harness.app.shared.options.reload();
    harness.resize(1200, 4000);
    harness.click(Role::Link, "Settings");
    open_group(&mut harness, "Recommendations");
    harness.settle();
    calls(&client);
    (client, harness)
}

/// The settings, with 150 typed for the songs of a day.
fn number_typed() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = settings();
    harness.click(Role::SpinButton, SIZE);
    write(&mut harness, "150");
    (client, harness)
}

fn saved(client: &Fake) -> Vec<String> {
    calls(client).into_iter().filter(|line| line.starts_with("config set")).collect()
}

const SAVED: &str = "config set -- recommend.daily_size 150";

fn is_saved_once(leave: impl FnOnce(&mut Harness<Gui>)) {
    let (client, mut harness) = number_typed();
    assert!(saved(&client).is_empty(), "nothing is saved while it is typed");
    leave(&mut harness);
    assert_eq!(until_called(&client, &mut harness, "config set")[0], SAVED);
    wait(&mut harness, idle);
    harness.settle();
    assert!(saved(&client).is_empty(), "once is enough");
}

#[test]
fn enter_saves_a_number_once() {
    is_saved_once(|harness| drop(harness.key(Key::Enter)));
}

#[test]
fn leaving_the_field_saves_a_number_once() {
    is_saved_once(|harness| drop(harness.key(Key::Tab)));
}

#[test]
fn a_number_that_a_button_changes_is_saved_at_once() {
    let (client, mut harness) = settings();
    let height = harness.get(Role::SpinButton, SIZE).center().1;
    let more = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some("Increase"));
    let more = more.min_by_key(|it| (it.center().1 - height).abs() as i32).unwrap().center();
    harness.click_at(more);
    let saved = until_called(&client, &mut harness, "config set");
    assert_eq!(saved[0], "config set -- recommend.daily_size 21");
}

#[test]
fn leaving_the_page_saves_a_number_once() {
    is_saved_once(|harness| drop(harness.click(Role::Link, "Home")));
}

#[test]
fn a_number_is_saved_before_the_gui_closes_or_it_stays_open() {
    let (client, mut harness) = number_typed();
    assert!(harness.app.close_requested(WindowId::MAIN));
    assert_eq!(saved(&client), [SAVED]);
    let (client, mut harness) = number_typed();
    refuse(&client, "config set", "The disk is full.");
    assert!(!harness.app.close_requested(WindowId::MAIN));
    until(&mut harness, "The disk is full.");
    assert!(harness.app.close_requested(WindowId::MAIN), "it does not hold the window for ever");
}

#[test]
fn an_error_of_something_else_does_not_hold_the_gui() {
    let (client, mut harness) = start();
    harness.app.shared.error = Some("No network".into());
    assert!(harness.app.close_requested(WindowId::MAIN));
    assert!(saved(&client).is_empty());
    let (client, mut harness) = number_typed();
    harness.app.shared.error = Some("No network".into());
    assert!(harness.app.close_requested(WindowId::MAIN), "the number was saved");
    assert_eq!(saved(&client), [SAVED]);
}

#[test]
fn a_server_that_does_not_answer_does_not_hold_the_gui() {
    let (client, mut harness) = number_typed();
    *client.held.lock().unwrap() = Some(SAVED.into());
    let asked = Instant::now();
    let closes = harness.app.close_requested(WindowId::MAIN);
    *client.held.lock().unwrap() = None;
    assert!(closes && asked.elapsed() < Duration::from_secs(3), "{:?}", asked.elapsed());
}

#[test]
fn a_name_that_is_refused_stays_in_the_dialog() {
    let (client, mut harness) = start();
    refuse(&client, "playlist rename", "There is a playlist Other already.");
    harness.app.shared.send(Box::new(|model, ui| model.shared.rename_playlist(ui, "Mix")));
    harness.settle();
    write(&mut harness, "Other");
    harness.key(Key::Enter);
    until(&mut harness, "There is a playlist Other already.");
    picture(&harness, "rename-refused");
    assert_eq!(harness.get(Role::TextInput, "New name").node.value(), Some("Other"));
    client.answers.lock().unwrap().remove(0);
    calls(&client);
    write(&mut harness, "Third");
    harness.key(Key::Enter);
    assert_eq!(until_called(&client, &mut harness, "playlist")[0], "playlist rename -- Mix Third");
    draw_until(&mut harness, "the dialog is gone", |h| h.find(Role::TextInput, "New name").is_none());
}

#[test]
fn a_position_that_is_not_there_can_be_corrected() {
    let (client, mut harness) = start();
    choose_move(&mut harness, 0, "Move to position…");
    harness.settle();
    write(&mut harness, "99");
    harness.key(Key::Enter);
    until(&mut harness, "The new position is a number from 1 to");
    calls(&client);
    write(&mut harness, "2");
    harness.key(Key::Enter);
    assert!(until_called(&client, &mut harness, "playlist move")[0].contains("--to=2"));
}

#[test]
fn links_stay_until_they_are_downloaded() {
    let (client, mut harness) = start();
    open_tool(&mut harness, "Sync and services");
    harness.settle();
    harness.click(Role::MultilineTextInput, "Playlist links");
    harness.type_text("https://open.spotify.com/playlist/abc");
    harness.settle();
    let download = |harness: &mut Harness<Gui>| {
        harness.click(Role::Button, "Download");
        until_called(&client, harness, "sync spotify");
        wait(harness, |gui| gui.shared.jobs.running() == 0);
        harness.settle();
    };
    refuse(&client, "sync spotify", "No network");
    download(&mut harness);
    assert!(links(&harness).contains("playlist/abc"), "they can be tried again");
    client.answers.lock().unwrap().remove(0);
    download(&mut harness);
    assert_eq!(links(&harness), "");
}

/// The job that downloads a playlist by link ends with `envelope`, and meanwhile another link was typed.
fn another_link_meanwhile(envelope: &Value) -> Harness<Gui> {
    let (client, mut harness) = start();
    answer(&client, "setup --programs", json!([{"name": "spotdl", "title": "spotDL", "state": "needed"}]));
    open_tool(&mut harness, "Sync and services");
    harness.settle();
    harness.click(Role::MultilineTextInput, "Playlist links");
    harness.type_text("spotify:playlist:abc");
    harness.settle();
    hold(&client);
    harness.click(Role::Button, "Download");
    job(&mut harness, |job| job.result.is_none());
    harness.click(Role::MultilineTextInput, "Playlist links");
    harness.key(Key::End);
    harness.type_text(" spotify:playlist:def");
    draw_until(&mut harness, "both links", |harness| links(harness).ends_with("def"));
    client.say(json!({"type": "finished", "job": 1, "envelope": envelope}));
    wait(&mut harness, |gui| gui.shared.jobs.running() == 0);
    harness.settle();
    harness
}

fn links(harness: &Harness<Gui>) -> String {
    harness.get(Role::MultilineTextInput, "Playlist links").node.value().unwrap_or_default().to_owned()
}

#[test]
fn a_link_that_is_typed_during_a_download_stays() {
    let done = json!({"ok": true, "data": {}, "meta": {"warnings": []}});
    let harness = another_link_meanwhile(&done);
    assert_eq!(links(&harness), "spotify:playlist:def");
}

#[test]
fn a_link_that_is_typed_before_the_offer_of_a_program_stays() {
    let missing = json!({"ok": false, "data": null, "meta": {"warnings": [], "needs": "spotdl"},
        "error": {"type": "ProgramMissingError", "message": "spotDL is not installed.", "exit_code": 1}});
    let mut harness = another_link_meanwhile(&missing);
    draw_until(&mut harness, "the offer", |h| h.find(Role::Button, "Not now").is_some());
    harness.settle();
    harness.click(Role::Button, "Not now");
    draw_until(&mut harness, "no offer", |h| h.find(Role::Button, "Not now").is_none());
    harness.settle();
    assert_eq!(links(&harness), "spotify:playlist:abc spotify:playlist:def");
}

#[test]
fn a_queue_that_gets_shorter_while_a_song_is_dragged_breaks_nothing() {
    let (client, mut harness) = start();
    report(&client, &mut harness, json!({}));
    let mut long = queue(&["One", "Two", "Three", "Four", "Five"], 1);
    for track in long.as_array_mut().unwrap() {
        track["file"] = Value::Null;
    }
    answer(&client, "player queue", long);
    harness.app.queue.tracks.reload();
    harness.click(Role::Button, "Up next");
    wait(&mut harness, |gui| gui.queue.is_settled());
    let grip = harness.get(Role::Button, "Drag Five").center();
    harness.press_at(grip);
    harness.move_to((grip.0, grip.1 - 30.0));
    harness.frame();
    until(&mut harness, "Move here");
    assert!(shows(&harness, "Five"));
    answer(&client, "player queue", queue(&["One", "Two"], 1));
    harness.app.queue.tracks.reload();
    wait(&mut harness, |gui| gui.queue.tracks.value.as_ref().is_some_and(|tracks| tracks.len() == 2));
    calls(&client);
    harness.frame();
    harness.release_at((grip.0, grip.1 - 60.0));
    harness.settle();
    assert!(calls(&client).iter().all(|line| !line.starts_with("player queue move")));
}

fn of(genre: &str) -> Rule {
    Rule { name: genre.into(), genre: vec![genre.into()], ..Rule::default() }
}

#[test]
fn a_rule_that_was_left_comes_back_with_undo() {
    let (_client, mut harness) = start_smart();
    harness.app.model.smart.write(of("Rap"), false);
    harness.settle();
    harness.click(Role::Button, "Back");
    harness.settle();
    assert!(!shows(&harness, "without saving"), "nothing was changed");
    harness.app.model.smart.write(of("Rap"), false);
    harness.app.model.smart.draft.as_mut().unwrap().rule.limit = 7;
    harness.settle();
    harness.click(Role::Button, "Back");
    until(&mut harness, "Left Rap without saving");
    harness.click(Role::Button, "Undo");
    harness.settle();
    assert_eq!(harness.app.model.smart.draft.as_ref().unwrap().rule.limit, 7);
    harness.click(Role::Button, "Back");
    until(&mut harness, "Left Rap without saving");
}

#[test]
fn a_late_preview_does_not_show_in_another_rule() {
    let (client, mut harness) = start_smart();
    let line = |genre: &str| format!("smart preview --rule={}", of(genre).json());
    for (genre, song) in [("Slow", "A - Wrong"), ("Fast", "B - Right")] {
        let preview = json!({"ok": true, "data": {"": [song]}, "error": null, "meta": {}});
        client.answers.lock().unwrap().insert(0, (line(genre), preview));
    }
    *client.held.lock().unwrap() = Some(line("Slow"));
    harness.app.model.smart.write(of("Slow"), false);
    draw_until(&mut harness, "the first is asked for", |_| *client.waits.lock().unwrap() == 1);
    harness.app.model.smart.write(of("Fast"), false);
    until(&mut harness, "Right");
    *client.held.lock().unwrap() = None;
    std::thread::sleep(Duration::from_millis(60));
    harness.settle();
    assert!(shows(&harness, "Right") && !shows(&harness, "Wrong"));
}

#[test]
fn a_second_click_while_music_starts_does_nothing() {
    let (client, mut harness) = start();
    calls(&client);
    harness.click(Role::Button, "Play");
    let line = until_called(&client, &mut harness, "play")[0].clone();
    wait(&mut harness, |gui| gui.shared.starting.is_none());
    *client.held.lock().unwrap() = Some(line.clone());
    harness.click(Role::Button, "Play");
    draw_until(&mut harness, "it starts", |_| *client.waits.lock().unwrap() == 1);
    assert!(harness.find(Role::Button, "Starting…").is_some());
    picture(&harness, "play-starting");
    harness.click(Role::Button, "Play");
    harness.advance(Duration::from_millis(100));
    *client.held.lock().unwrap() = None;
    wait(&mut harness, |gui| gui.shared.starting.is_none());
    assert_eq!(calls(&client).iter().filter(|asked| **asked == line).count(), 1);
}

//! The lyrics of a song are changed, removed and written down again in a dialog.

use cpui::{Key, Shortcut};

use super::clickable::tab_to;
use super::features::{answer, until, until_called};
use super::fetch_lyrics::two;
use super::gallery::look_in_sizes;
use super::player::report;
use super::*;
use crate::state::lyrics_form::EDIT;

const WHISPER: &str = "Written down by listening (may be wrong)";
const TEXT: &str = "[00:12.50] The lamps are out along the pier\n[00:15.00] And every boat is turning home";
const AGAIN: &str = "Write down again…";

fn read(origin: &str, again: bool, text: &str) -> Value {
    json!({"file": "Two.mp3", "state": "ready", "origin": "x", "origin_in_words": origin,
           "can_transcribe_again": again, "can_undo": false, "text": text, "lines": []})
}

/// The dialog of "Two", whose lyrics are these.
fn open(origin: &str, again: bool, text: &str) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "lyrics read", read(origin, again, text));
    open_again(&mut harness);
    calls(&client);
    (client, harness)
}

fn open_again(harness: &mut Harness<Gui>) {
    choose(harness, 1, EDIT);
    draw_until(harness, "the dialog", is_open);
    harness.settle();
}

fn press_edit(client: &Fake, harness: &mut Harness<Gui>) {
    calls(client);
    harness.click(Role::Button, EDIT);
    until_called(client, harness, "lyrics read");
    harness.settle();
    assert!(is_open(harness));
}

fn is_open(harness: &Harness<Gui>) -> bool {
    harness.find(Role::MultilineTextInput, "Lyrics").is_some()
}

fn typed(harness: &Harness<Gui>) -> &str {
    &harness.app.model.forms.lyrics.form.now
}

fn refuse(client: &Fake, line: &str, error: Value) {
    let refused = json!({"ok": false, "data": null, "error": error, "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, (line.into(), refused));
}

fn line_without_time(line: usize) -> Value {
    let text = format!(
        "Line {line} has no time, but others have one. Put one in front, such as [00:21.00], or take all times away."
    );
    json!({"type": "LineError", "message": text, "exit_code": 2, "line": line})
}

#[test]
fn the_dialog_says_who_they_are_from_and_only_a_program_can_listen_again() {
    for (origin, again) in [
        (WHISPER, true),
        ("Found on LRCLIB", false),
        ("Came with the song", false),
        ("Edited by hand", false),
    ] {
        let (_, harness) = open(origin, again, TEXT);
        assert!(shows(&harness, origin) && shows(&harness, "Lyrics of Two"));
        assert_eq!(typed(&harness), TEXT);
        assert_eq!(harness.find(Role::Button, AGAIN).is_some(), again, "{origin}");
        assert!(harness.find(Role::Button, "Remove lyrics").is_some());
        assert!(harness.get(Role::Button, "Save").node.is_disabled(), "nothing was changed");
    }
    let (_, harness) = open("No lyrics", false, "");
    assert!(harness.find(Role::Button, "Remove lyrics").is_none(), "there is nothing to remove");
}

#[test]
fn what_is_typed_is_saved_and_that_is_undone_and_redone() {
    let (client, mut harness) = open("Found on LRCLIB", false, TEXT);
    harness.type_text("ليل ");
    harness.key(Key::Enter);
    harness.settle();
    let now = format!("ليل \n{TEXT}");
    assert_eq!(typed(&harness), now, "the cursor was in front, and Enter begins a line");
    assert!(harness.find(Role::Button, "Remove lyrics").is_none(), "it would lose what was typed");
    harness.shortcut(Shortcut::command(Key::Enter));
    let line = until_called(&client, &mut harness, "lyrics edit").remove(0);
    assert_eq!(line, format!("lyrics edit --text={now} -- Two.mp3"));
    until(&mut harness, "Saved the lyrics of Two");
    harness.settle();
    assert!(!is_open(&harness) && !shows(&harness, "are not saved"));
    for (button, next) in [("Undo", "Redo"), ("Redo", "Redo")] {
        wait(&mut harness, idle);
        harness.settle();
        calls(&client);
        harness.click(Role::Button, button);
        assert!(until_called(&client, &mut harness, "undo").contains(&"undo --lyrics=Two.mp3".to_owned()));
        draw_until(&mut harness, next, |harness| harness.find(Role::Button, next).is_some());
        assert!(shows(&harness, "The lyrics are as they were"));
    }
}

#[test]
fn lyrics_are_removed_without_a_question_and_undo_brings_them_back() {
    let (client, mut harness) = open("Found on LRCLIB", false, TEXT);
    harness.click(Role::Button, "Remove lyrics");
    assert_eq!(until_called(&client, &mut harness, "lyrics")[0], "lyrics remove -- Two.mp3");
    until(&mut harness, "Removed the lyrics of Two");
    wait(&mut harness, idle);
    harness.settle();
    harness.click(Role::Button, "Undo");
    assert!(
        until_called(&client, &mut harness, "undo").contains(&"undo --lyrics=Two.mp3".to_owned()),
        "the change is taken back"
    );
}

#[test]
fn an_error_about_a_line_puts_the_cursor_there() {
    let (client, mut harness) = open("Found on LRCLIB", false, "[00:01.00] a\nb\n[00:03.00] c");
    refuse(&client, "lyrics edit", line_without_time(2));
    harness.type_text("x");
    harness.settle();
    harness.click(Role::Button, "Save");
    until(&mut harness, "Line 2 has no time");
    harness.settle();
    harness.type_text("[00:02.00] ");
    harness.settle();
    assert_eq!(typed(&harness), "x[00:01.00] a\n[00:02.00] b\n[00:03.00] c", "what was typed is kept");
}

#[test]
fn writing_down_again_asks_first_and_can_be_undone() {
    let (client, mut harness) = open(WHISPER, true, TEXT);
    harness.click(Role::Button, AGAIN);
    until(&mut harness, "Write down the lyrics of Two again?");
    harness.settle();
    assert!(shows(&harness, "replaces these lyrics"));
    assert_eq!(calls(&client), Vec::<String>::new());
    answer(&client, "lyrics --no-fetch", json!({"written": ["Two.mp3"], "no_speech": [], "failed": {}}));
    harness.click(Role::Button, "Write them down again");
    let line = until_called(&client, &mut harness, "lyrics --no-fetch").remove(0);
    assert_eq!(line, "lyrics --no-fetch transcribe --force -- Two.mp3");
    until(&mut harness, "Wrote down the lyrics of Two");
    wait(&mut harness, idle);
    harness.settle();
    harness.click(Role::Button, "Undo");
    until_called(&client, &mut harness, "undo --lyrics=Two.mp3");
}

#[test]
fn nothing_heard_changes_nothing_and_a_missing_program_leads_to_its_setting() {
    let (client, mut harness) = open(WHISPER, true, TEXT);
    answer(&client, "lyrics --no-fetch", json!({"written": [], "no_speech": ["Two.mp3"], "failed": {}}));
    harness.click(Role::Button, AGAIN);
    harness.settle();
    harness.click(Role::Button, "Write them down again");
    until(&mut harness, "No words were heard in “Two”. Its lyrics stay as they are.");
    harness.advance(Duration::from_secs(10));
    open_again(&mut harness);
    let missing = json!({"type": "SettingError", "message": "Config key lyrics.whisper_cli names 'whisper-cli', which is not found.",
        "exit_code": 2, "action": "edit_settings", "setting": "lyrics.whisper_cli"});
    refuse(&client, "lyrics --no-fetch", missing);
    harness.click(Role::Button, AGAIN);
    harness.settle();
    harness.click(Role::Button, "Write them down again");
    until(&mut harness, "Problems: Write down the lyrics of Two");
    harness.settle();
    harness.click(Role::Button, "Open Settings");
    wait(&mut harness, |gui| gui.page == Page::Settings);
}

#[test]
fn what_was_typed_stays_when_the_dialog_is_closed() {
    let (client, mut harness) = open("Found on LRCLIB", false, TEXT);
    harness.type_text("New ");
    harness.key(Key::Escape);
    until(&mut harness, "Your changes to the lyrics of Two are not saved");
    harness.settle();
    assert_eq!(harness.app.unsaved(), ["the lyrics of “Two”"]);
    harness.click(Role::Button, "Go on");
    harness.settle();
    assert!(typed(&harness).starts_with("New [") && is_open(&harness));
    assert_eq!(calls(&client), Vec::<String>::new(), "they are not read again");
    harness.click(Role::Button, "Discard changes");
    harness.settle();
    assert_eq!(typed(&harness), TEXT);
    harness.key(Key::Escape);
    harness.settle();
    assert!(!shows(&harness, "are not saved") && harness.app.unsaved().is_empty());
}

#[test]
fn a_time_is_set_by_ear() {
    let (client, mut harness) = open("Found on LRCLIB", false, "one\ntwo");
    let set = "Set the time of this line";
    assert!(harness.get(Role::Button, set).node.is_disabled() && shows(&harness, "Play the song first"));
    let row = harness.get(Role::Button, set).center().1;
    let buttons = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some("Play"));
    let play = buttons.map(|it| it.center()).find(|at| (at.1 - row).abs() < 2.0).unwrap();
    harness.click_at(play);
    harness.settle();
    let plays = |line: &String| line.starts_with("query") && line.contains("Two") && line.contains("| play");
    draw_until(&mut harness, "playing", |_| client.calls.lock().unwrap().iter().any(plays));
    report(&client, &mut harness, json!({"state": "paused", "position": 21.0}));
    harness.settle();
    let clock = |harness: &Harness<Gui>| {
        let position = harness.app.player.now.position.unwrap();
        crate::state::lyrics_times::line_time("", 0, position).text
    };
    let time = clock(&harness);
    harness.shortcut(Shortcut::command('t'));
    harness.settle();
    assert_eq!(typed(&harness), format!("{time}one\ntwo"));
    harness.click(Role::Button, set);
    harness.settle();
    assert_eq!(typed(&harness), format!("{time}one\n{time}two"), "the cursor went to the next line");
    assert!(shows(&harness, "Line 2 begins at 0:"));
}

const BY_WORD: &str = "[00:12.50] <00:12.50>The <00:12.90>lamps\n[00:15.00] <00:15.00>And <00:15.40>every";
const WORDS: &str = "Times of the words";

fn open_with_words() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let mut told = read("Found on NetEase", false, "[00:12.50] The lamps\n[00:15.00] And every");
    told["text_with_words"] = BY_WORD.into();
    answer(&client, "lyrics read", told);
    open_again(&mut harness);
    calls(&client);
    (client, harness)
}

#[test]
fn the_times_of_the_words_are_shown_and_set_by_ear() {
    let (client, mut harness) = open_with_words();
    assert!(!typed(&harness).contains('<'));
    harness.key(Key::Down);
    harness.key(Key::Up);
    harness.click(Role::CheckBox, WORDS);
    harness.settle();
    assert_eq!(typed(&harness), BY_WORD);
    assert!(harness.get(Role::Button, "Save").node.is_disabled(), "only another view of the same lyrics");
    report(&client, &mut harness, json!({"state": "paused", "position": 12.0}));
    harness.settle();
    for _ in 0..2 {
        harness.shortcut(Shortcut::command('t'));
        harness.settle();
    }
    assert!(shows(&harness, "“lamps” begins at 0:"));
    assert!(harness.get(Role::CheckBox, WORDS).node.is_disabled(), "what was set would be lost");
    let (first, rest) = typed(&harness).split_once('\n').unwrap();
    assert!(!first.contains("12.50") && !first.contains("12.90"), "{first}");
    assert_eq!(rest, BY_WORD.split_once('\n').unwrap().1);
    let now = typed(&harness).to_owned();
    harness.shortcut(Shortcut::command(Key::Enter));
    let line = until_called(&client, &mut harness, "lyrics edit").remove(0);
    assert_eq!(line, format!("lyrics edit --text={now} -- Two.mp3"));
}

#[test]
fn the_keyboard_stays_on_what_shows_the_times_of_the_words() {
    let (_, mut harness) = open_with_words();
    let focused = |harness: &Harness<Gui>| harness.focused().and_then(|it| it.name().map(str::to_owned));
    assert_eq!(focused(&harness).as_deref(), Some("Lyrics"));
    tab_to(&mut harness, WORDS);
    harness.key(Key::Space);
    harness.settle();
    assert_eq!((typed(&harness), focused(&harness).as_deref()), (BY_WORD, Some(WORDS)));
    look_in_sizes(&mut harness, "lyrics-words");
}

#[test]
fn lyrics_without_times_of_words_do_not_offer_them() {
    let (_, harness) = open("Found on LRCLIB", false, TEXT);
    assert!(harness.find(Role::CheckBox, WORDS).is_none());
}

#[test]
fn it_fits_with_an_error_in_every_size() {
    let arabic = "[00:12.50] يا ليل يا عين\n[00:15.00] The lamps are out along the pier\nوالقمر طالع\n[00:21.00] a\n[00:24.00] b";
    let (client, mut harness) = open(WHISPER, true, arabic);
    report(&client, &mut harness, json!({"state": "paused", "position": 21.0}));
    look_in_sizes(&mut harness, "lyrics-form");
    refuse(&client, "lyrics edit", line_without_time(3));
    harness.type_text(" ");
    harness.click(Role::Button, "Save");
    until(&mut harness, "Line 3 has no time");
    for (size, scale) in [((1366, 768), 1.0), ((900, 480), 1.0), ((900, 480), 1.5)] {
        harness.resize(size.0, size.1);
        harness.ctx.set_system_text_scale(scale);
        harness.settle();
        picture(&harness, &format!("lyrics-error-{}-{scale}", size.1));
        let [field, save] = [(Role::MultilineTextInput, "Lyrics"), (Role::Button, "Save")]
            .map(|(role, name)| harness.get(role, name).rect());
        assert!(save.bottom() < size.1 as f32 - 16.0, "{save:?} at {size:?}, text {scale}");
        assert!(field.y > 16.0 && field.h >= 76.0 * scale, "{field:?} at {size:?}, text {scale}");
    }
}

#[test]
fn now_playing_and_the_details_lead_to_it() {
    let (client, mut harness) = start();
    let mut song = two(&["First words"]);
    song["lyrics_from"] = WHISPER.into();
    answer(&client, "show", song);
    answer(&client, "lyrics read", read(WHISPER, true, TEXT));
    harness.click(Role::Button, "Show details");
    harness.click_at(harness.all(Role::Row)[1].center());
    until(&mut harness, WHISPER);
    press_edit(&client, &mut harness);
    harness.settle();
    harness.key(Key::Escape);
    harness.settle();
    report(&client, &mut harness, json!({}));
    harness.click(Role::Button, "Now playing");
    until(&mut harness, WHISPER);
    look_in_sizes(&mut harness, "lyrics-from");
    press_edit(&client, &mut harness);
    harness.key(Key::Escape);
    harness.settle();
    harness.click(Role::RadioButton, "Up next");
    harness.settle();
    assert!(harness.find(Role::Button, EDIT).is_none() && !shows(&harness, WHISPER));
}

#[test]
fn the_keyboard_goes_through_the_dialog_and_back_to_what_opened_it() {
    let (client, mut harness) = start();
    answer(&client, "show", two(&["First words"]));
    answer(&client, "lyrics read", read(WHISPER, true, TEXT));
    report(&client, &mut harness, json!({"state": "paused"}));
    harness.click(Role::Button, "Now playing");
    until(&mut harness, "First words");
    harness.settle();
    tab_to(&mut harness, EDIT);
    calls(&client);
    harness.key(Key::Enter);
    until_called(&client, &mut harness, "lyrics read");
    harness.settle();
    let focused = |harness: &Harness<Gui>| harness.focused().and_then(|it| it.name().map(str::to_owned));
    let mut order = Vec::new();
    for _ in 0..7 {
        order.extend(focused(&harness));
        harness.key(Key::Tab);
        harness.settle();
    }
    let all = ["Lyrics", "Play", "Set the time of this line", "Remove lyrics", AGAIN, "Cancel", "Lyrics"];
    assert_eq!(order, all, "Save is greyed, and nothing behind the dialog is reached");
    harness.key(Key::Escape);
    harness.settle();
    assert!(!is_open(&harness));
    assert_eq!(focused(&harness).as_deref(), Some(EDIT));
}

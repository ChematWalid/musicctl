//! Looking for the lyrics of songs where they are missing.

use cpui::Shortcut;

use super::clickable::{asked, tab_to};
use super::features::{answer, until};
use super::player::report;
use super::suggestions::{hold, job};
use super::*;
use crate::state::lyrics::WRITE;

/// What `lyrics fix` says of these songs, as (file, before, now), with so many questions without an answer.
fn fixed(songs: &[(&str, &str, &str)], failed: usize) -> Value {
    let songs: Vec<_> =
        songs.iter().map(|(file, before, now)| json!({"file": file, "before": before, "now": now})).collect();
    let data = json!({"songs": songs, "failed": failed});
    let error = (failed > 0).then(|| json!({"type": "ExitCode", "message": "", "exit_code": 7}));
    json!({"ok": failed == 0, "data": data, "error": error, "meta": {"warnings": []}})
}

fn says(client: &Fake, line: &str, envelope: Value) {
    client.answers.lock().unwrap().insert(0, (line.into(), envelope));
}

/// What `show` says of "Two", with lyrics or without.
pub fn two(words: &[&str]) -> Value {
    let timed: Vec<_> = words
        .iter()
        .enumerate()
        .map(|(i, text)| json!({"start": i * 2, "end": i * 2 + 2, "text": text, "words": []}))
        .collect();
    json!({"title": "Two", "artist": "A", "artists": ["A"], "file": "Two.mp3", "lyrics": words.join("\n"),
           "lyrics_by": "", "timed": timed})
}

/// Whether whisper is set up.
fn listens(client: &Fake, can: bool) {
    let files = if can { json!(["Two.mp3"]) } else { json!([]) };
    answer(client, "--dry-run lyrics", json!({"would_transcribe": files}));
}

/// Now playing with "Two", which has no lyrics.
pub fn wordless() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "show", two(&[]));
    report(&client, &mut harness, json!({}));
    harness.click(Role::Button, "Now playing");
    until(&mut harness, "No lyrics");
    harness.settle();
    picture(&harness, "fetch");
    calls(&client);
    (client, harness)
}

fn buttons(harness: &Harness<Gui>, name: &str) -> usize {
    harness.all(Role::Button).iter().filter(|it| it.name() == Some(name)).count()
}

#[test]
fn the_menu_of_a_song_fetches_its_lyrics() {
    let (client, mut harness) = start();
    says(&client, "lyrics fix", fixed(&[("Two.mp3", "missing", "ready")], 0));
    choose(&mut harness, 1, "Fetch lyrics");
    assert_eq!(asked(&client, &mut harness, "lyrics"), "lyrics fix -- Two.mp3");
    until(&mut harness, "Found the lyrics of “Two”");
    harness.settle();
    let row = harness.all(Role::Row)[1].center();
    harness.secondary_click_at(row);
    harness.settle();
    assert!(harness.find(Role::MenuItem, "Copy artist and title").is_some());
    assert!(harness.find(Role::MenuItem, "Fetch lyrics").is_none(), "it has good ones now");
}

#[test]
fn several_songs_are_one_job_and_each_is_asked_for_once() {
    let (client, mut harness) = start();
    let found = [("One.mp3", "missing", "ready"), ("Two.mp3", "missing", "missing")];
    says(&client, "lyrics fix", fixed(&found, 0));
    let row = harness.all(Role::Row)[0].center();
    harness.click_at(row);
    harness.shortcut(Shortcut::command('a'));
    harness.settle();
    choose(&mut harness, 0, "Fetch lyrics for 3 songs");
    assert_eq!(asked(&client, &mut harness, "lyrics"), "lyrics fix -- One.mp3 Two.mp3");
    assert_eq!(harness.app.shared.jobs.all()[0].title, "Fetch lyrics for 2 songs");
    until(&mut harness, "Lyrics found for 1 of 2 songs");
}

/// Each line leads to its place in the song.
#[test]
fn found_lyrics_show_at_once_for_the_song_that_plays() {
    let (client, mut harness) = wordless();
    hold(&client);
    tab_to(&mut harness, "Fetch lyrics");
    harness.key(cpui::Key::Enter);
    job(&mut harness, |job| job.entry.is_some());
    assert!(shows(&harness, "Looking for lyrics…"));
    assert_eq!(buttons(&harness, "Fetch lyrics"), 0, "it is not asked twice");
    assert_eq!(calls(&client), ["lyrics fix -- Two.mp3"]);

    answer(&client, "show", two(&["First words", "Second words"]));
    client
        .say(json!({"type": "finished", "job": 1, "envelope": fixed(&[("Two.mp3", "missing", "ready")], 0)}));
    wait(&mut harness, |gui| gui.words.value.as_ref().is_some_and(|it| !it.timed.is_empty()));
    assert_eq!(harness.app.player.now.file.as_deref(), Some("Two.mp3"), "the same song");
    assert!(!shows(&harness, "No lyrics"));
    assert!(harness.find(Role::Link, "First words").is_some(), "they are on the page");
}

#[test]
fn what_nobody_has_can_be_written_down_if_whisper_is_set_up() {
    for can in [true, false] {
        let (client, mut harness) = wordless();
        listens(&client, can);
        says(&client, "lyrics fix", fixed(&[("Two.mp3", "missing", "missing")], 0));
        harness.click(Role::Button, "Fetch lyrics");
        asked(&client, &mut harness, "--dry-run lyrics");
        assert!(shows(&harness, "No lyrics found."));
        assert_eq!(buttons(&harness, WRITE), usize::from(can));
        picture(&harness, &format!("not-found-{can}"));
        if !can {
            continue;
        }
        calls(&client);
        answer(&client, "lyrics --no-fetch", json!({"written": ["Two.mp3"], "no_speech": [], "failed": {}}));
        answer(&client, "show", two(&["What was heard"]));
        harness.click(Role::Button, WRITE);
        let line = asked(&client, &mut harness, "lyrics");
        assert_eq!(line, "lyrics --no-fetch transcribe -- Two.mp3");
        wait(&mut harness, |gui| gui.words.value.as_ref().is_some_and(|it| !it.timed.is_empty()));
    }
}

#[test]
fn the_message_can_have_them_written_down_too() {
    let (client, mut harness) = start();
    listens(&client, true);
    says(&client, "lyrics fix", fixed(&[("Two.mp3", "missing", "missing")], 0));
    choose(&mut harness, 1, "Fetch lyrics");
    until(&mut harness, "No lyrics found for “Two”");
    harness.settle();
    calls(&client);
    harness.click(Role::Button, WRITE);
    assert_eq!(asked(&client, &mut harness, "lyrics"), "lyrics --no-fetch transcribe -- Two.mp3");
}

#[test]
fn without_a_network_it_does_not_say_that_there_are_none() {
    let (client, mut harness) = wordless();
    says(&client, "lyrics fix", fixed(&[("Two.mp3", "missing", "missing")], 1));
    harness.click(Role::Button, "Fetch lyrics");
    until(&mut harness, "No answer. Is there a network?");
    harness.settle();
    assert!(!shows(&harness, "No lyrics found"));
    picture(&harness, "offline");
    calls(&client);
    harness.click(Role::Button, "Try again");
    assert_eq!(asked(&client, &mut harness, "lyrics"), "lyrics fix -- Two.mp3");
}

#[test]
fn the_details_of_a_song_fetch_its_lyrics() {
    let (client, mut harness) = start();
    answer(&client, "show", two(&[]));
    harness.click(Role::Button, "Show details");
    let row = harness.all(Role::Row)[1].center();
    harness.click_at(row);
    until(&mut harness, "No lyrics");
    says(&client, "lyrics fix", fixed(&[("Two.mp3", "missing", "ready")], 0));
    answer(&client, "show", two(&["First words"]));
    harness.click(Role::Button, "Fetch lyrics");
    assert_eq!(asked(&client, &mut harness, "lyrics"), "lyrics fix -- Two.mp3");
    until(&mut harness, "First words");
}

#[test]
fn a_search_that_fails_can_be_done_again() {
    let (client, mut harness) = wordless();
    let locked = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "LockError", "message": "Another musicctl changes the library.", "exit_code": 1}});
    says(&client, "lyrics fix", locked);
    harness.click(Role::Button, "Fetch lyrics");
    until(&mut harness, "Another musicctl changes the library.");
    harness.settle();
    assert_eq!(buttons(&harness, "Fetch lyrics"), 1);
}

#[test]
fn a_message_says_that_there_is_no_network() {
    let (client, mut harness) = start();
    says(&client, "lyrics fix", fixed(&[("Two.mp3", "missing", "missing")], 1));
    choose(&mut harness, 1, "Fetch lyrics");
    until(&mut harness, "Could not look for the lyrics of “Two”");
    assert!(!shows(&harness, "No lyrics found"));
}

#[test]
fn the_button_is_in_reach_in_every_window() {
    let (_, mut harness) = wordless();
    let least = crate::theme::size::WINDOW_MIN;
    for (width, height) in [(1200.0, 760.0), (900.0, 619.0), least] {
        harness.resize(width as u32, height as u32);
        harness.settle();
        let button = harness.get(Role::Button, "Fetch lyrics").rect();
        let bar = harness.get(Role::Button, "Now playing").rect();
        assert!(button.bottom() <= bar.y && button.right() <= width, "{button:?} at {width}x{height}");
    }
}

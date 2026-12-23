//! Listening to suggested songs before downloading them, through the window.

use super::features::{answer, until, until_called};
use super::*;
use crate::state::jobs::Job;

const URL: &str = "https://music.youtube.com/watch?v=";

fn song(title: &str, file: Option<&str>) -> Value {
    json!({"artist": "New", "title": title, "url": format!("{URL}{title}"), "video_id": title,
           "seed": "A - One", "duration": 185, "file": file, "cover": null})
}

/// The Discover page with three suggestions; the library has the last one.
fn discover() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let songs = [song("First", None), song("Second", None), song("Third", Some("Third.mp3"))];
    answer(&client, "recommend last", json!({"recommendations": songs}));
    harness.click(Role::Link, "Discover");
    until(&mut harness, "First");
    calls(&client);
    (client, harness)
}

fn fails(client: &Fake, line: &str, why: &str) {
    let envelope = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "MusicctlError", "message": why, "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, (line.into(), envelope));
}

/// Jobs do not end by themselves from now on.
pub fn hold(client: &Fake) {
    client.ended.lock().unwrap().push((json!(0), json!({"ok": true, "meta": {"warnings": []}})));
}

pub fn job(harness: &mut Harness<Gui>, done: impl Fn(&Job) -> bool) {
    for _ in 0..500 {
        harness.frame();
        if harness.app.shared.jobs.all().first().is_some_and(&done) {
            harness.frame();
            return;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    panic!("the job is not so");
}

fn previewing(client: &Fake, harness: &mut Harness<Gui>, state: &str) {
    let now = json!({"player": "mpv", "state": state, "artist": "New", "title": "First",
                     "url": format!("{URL}First"), "preview": true, "position": 1.0});
    answer(client, "player status", now.clone());
    let mut event = now;
    event["type"] = "player".into();
    client.say(event);
    wait(harness, |gui| gui.player.now.preview);
}

#[test]
fn the_last_suggestions_are_there_at_once() {
    let (_, harness) = discover();
    for text in ["First", "A - One", "3:05", "In your library"] {
        assert!(shows(&harness, text), "{text}");
    }
    assert!(harness.find(Role::Button, "Preview: New - First").is_some());
    assert!(harness.find(Role::Button, "Play: New - Third").is_some(), "a normal song");
}

#[test]
fn a_preview_goes_on_through_the_suggestions_that_are_new() {
    let (client, mut harness) = discover();
    answer(&client, "play --background", json!({"player": "mpv", "url": []}));
    harness.click(Role::Button, "Preview: New - Second");
    let lines = until_called(&client, &mut harness, "play");
    assert_eq!(lines, [format!("play --background --start=2 --url {URL}First {URL}Second")]);
    assert_eq!(client.previews.lock().unwrap().as_deref(), Some("mpv"), "it ends with the window");
    assert_eq!(*client.owned.lock().unwrap(), None, "the music that waits may be of another program");
}

#[test]
fn a_preview_that_loads_can_be_cancelled() {
    let (client, mut harness) = discover();
    hold(&client);
    harness.click(Role::Button, "Preview: New - First");
    job(&mut harness, Job::can_cancel);
    assert!(shows(&harness, "Loading…"));
    harness.click(Role::Button, "Cancel: New - First");
    job(&mut harness, |job| job.cancelled);
    assert!(harness.find(Role::Button, "Preview: New - First").is_some());
}

#[test]
fn the_bar_says_that_a_preview_plays_and_downloads_it() {
    let (client, mut harness) = discover();
    previewing(&client, &mut harness, "playing");
    assert!(shows(&harness, "Preview plays"));
    // In the bar: that of the row is a cell.
    harness.click(Role::Button, "Add to library");
    harness.click(Role::MenuItem, "Other");
    let lines = until_called(&client, &mut harness, "batch");
    assert!(lines[0].starts_with("batch --playlist=Other -- "), "{lines:?}");

    answer(&client, "player stop", json!({"player": "mpv", "state": "paused", "title": "Mine"}));
    harness.click(Role::Button, "Stop: New - First");
    wait(&mut harness, |gui| !gui.player.now.preview);
    assert_eq!(calls(&client), ["player stop"]);
    assert!(harness.find(Role::Button, "Add to library").is_none());
    assert!(shows(&harness, "Mine"), "the music from before is there again");
}

/// The colour that fills most of a square left of a text, where its cover is.
fn sleeve(harness: &Harness<Gui>, text: cpui::Rect, side: f32) -> u32 {
    let picture = harness.snapshot();
    let (right, middle) = (text.x - 12.0, text.y + text.h);
    let mut counts = std::collections::HashMap::new();
    for y in (middle - side / 4.0) as usize..(middle + side / 4.0) as usize {
        for x in (right - side) as usize..right as usize {
            *counts.entry(picture.pixels[y * picture.width as usize + x]).or_insert(0) += 1;
        }
    }
    counts.into_iter().max_by_key(|&(_, count)| count).unwrap().0
}

#[test]
fn a_song_without_a_cover_looks_the_same_in_the_bar() {
    let (client, mut harness) = discover();
    previewing(&client, &mut harness, "playing");
    // Grey until it is known that the library has none.
    wait(&mut harness, |gui| !gui.shared.covers.is_loading());
    let names =
        harness.all(Role::Label).into_iter().filter(|it| it.name().is_some_and(|name| name == "First"));
    let places: Vec<_> = names.map(|it| it.rect()).collect();
    let [row, bar] = places[..] else { panic!("{places:?}") };
    let (row, bar) = if row.y < bar.y { (row, bar) } else { (bar, row) };
    assert_eq!(sleeve(&harness, row, 40.0), sleeve(&harness, bar, 60.0));
}

#[test]
fn a_paused_preview_says_so() {
    let (client, mut harness) = discover();
    previewing(&client, &mut harness, "paused");
    assert!(shows(&harness, "Preview is paused"));
}

#[test]
fn closing_ends_a_preview_without_a_question() {
    let (client, mut harness) = discover();
    client.own_player(Some("mpv"));
    client.own_preview(Some("mpv"));
    previewing(&client, &mut harness, "playing");
    assert!(harness.app.close_requested(WindowId::MAIN));
    assert!(client.previews.lock().unwrap().is_some() && client.owned.lock().unwrap().is_some());
}

#[test]
fn a_preview_that_ended_is_not_stopped_with_the_window() {
    let (client, mut harness) = discover();
    client.own_preview(Some("mpv"));
    assert!(harness.app.close_requested(WindowId::MAIN));
    assert_eq!(*client.previews.lock().unwrap(), None);
}

#[test]
fn a_blocked_song_is_marked_and_the_next_one_offered() {
    let (client, mut harness) = discover();
    fails(&client, "play --background --start=1", "This song is blocked or gone on YouTube.");
    harness.click(Role::Button, "Preview: New - First");
    until_called(&client, &mut harness, "play");
    until(&mut harness, "This song is blocked");
    harness.settle();
    harness.frame();
    assert!(harness.find(Role::Button, "Try again: New - First").is_some());
    harness.click(Role::Button, "Try the next one");
    let lines = until_called(&client, &mut harness, "play");
    assert_eq!(lines, [format!("play --background --start=1 --url {URL}Second")]);
}

#[test]
fn a_download_shows_how_far_it_is_and_ends_in_the_library() {
    let (client, mut harness) = discover();
    hold(&client);
    harness.click(Role::Button, "Add to a playlist: New - First");
    harness.click(Role::MenuItem, "Other");
    job(&mut harness, Job::can_cancel);
    assert!(shows(&harness, "Downloading…"));
    client.say(json!({"type": "progress", "job": 1, "done": 40.0, "total": 100.0, "message": ""}));
    job(&mut harness, |job| job.done == 40.0);
    assert!(shows(&harness, "Downloading… 40 %"));

    answer(&client, "recommend last", json!({"recommendations": [song("First", Some("First.mp3"))]}));
    client.say(json!({"type": "finished", "job": 1,
                      "envelope": {"ok": true, "data": {}, "meta": {"warnings": []}}}));
    until(&mut harness, "Play: New - First");
    calls(&client);
    harness.click(Role::Button, "Play: New - First");
    let lines = until_called(&client, &mut harness, "query");
    assert!(lines[0].contains("First") && lines[0].ends_with("| play --background"), "{lines:?}");
}

#[test]
fn dismissing_can_be_undone() {
    let (client, mut harness) = discover();
    answer(&client, "recommend last", json!({"recommendations": [song("Second", None)]}));
    harness.click(Role::Button, "Not interested: New - First");
    until(&mut harness, "Not suggested again: New - First");
    wait(&mut harness, |gui| !gui.suggestions.found.loading && !gui.suggestions.found.is_new());
    assert_eq!(calls(&client), [format!("recommend dismiss {URL}First")]);
    assert!(harness.find(Role::Button, "Preview: New - First").is_none());
    harness.click(Role::Button, "Undo");
    assert_eq!(
        until_called(&client, &mut harness, "recommend restore"),
        [format!("recommend restore {URL}First")]
    );
}

#[test]
fn more_like_this_starts_from_the_song() {
    let (client, mut harness) = discover();
    fails(&client, "recommend --size", "YouTube does not answer.");
    harness.click(Role::Button, "More like this: New - Second");
    let lines = until_called(&client, &mut harness, "recommend");
    assert_eq!(lines, ["recommend --size=15 --seed=New - Second"]);
    assert!(shows(&harness, "YouTube does not answer.") && shows(&harness, "First"), "the old ones stay");
}

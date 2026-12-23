//! Pushing to YouTube Music.

use super::features::{until, until_called};
use super::*;

const LINE: &str = "push ytmusic --privacy=PRIVATE -- Other";

fn song(label: &str, video: Option<&str>, was: Option<&str>, problem: &str) -> Value {
    json!({"file": format!("{label}.mp3"), "label": label, "video_id": video, "from": null, "was": was,
           "problem": problem})
}

/// A push of three songs: one was corrected, one is left out.
fn pushed(confirmed: Option<bool>) -> Value {
    json!({"ok": false, "error": null, "meta": {"warnings": []}, "data": {"service": "ytmusic", "results": [{
    "playlist": "Other", "tracks": 3, "pushed": 2, "not_found": 1, "corrected": 1,
    "confirmed": confirmed, "in_order": confirmed.filter(|it| *it), "songs": [
        song("A - One", Some("aaaaaaaaaaa"), None, ""),
        song("A - Two", Some("bbbbbbbbbbb"), Some("ccccccccccc"), ""),
        song("ليل - قمر", None, None, "no video with the same title, artist and length was found"),
    ]}]}})
}

/// The question of the menu of the playlist "Other".
fn ask(harness: &mut Harness<Gui>) {
    harness.secondary_click(Role::Link, "Other");
    harness.settle();
    harness.click(Role::MenuItem, "Push to YouTube Music…");
    harness.settle();
}

#[test]
fn what_a_push_would_change_is_shown_in_its_question() {
    let (client, mut harness) = start();
    client.answers.lock().unwrap().push((
        "--dry-run push".into(),
        json!({"ok": true, "data": {}, "error": null,
        "meta": {"warnings": [], "would": [
            {"what": "add 1 song to Other there", "items": ["A - One"], "deletes": false},
            {"what": "remove 1 song that only Other there has", "items": ["B - Old"], "deletes": true},
            {"what": "correct 1 video", "items": ["A - Two: right, instead of wrong"], "deletes": false}]}}),
    ));
    ask(&mut harness);
    calls(&client);
    harness.click(Role::Button, "Preview: Push");
    until(&mut harness, "Would correct 1 video");
    harness.settle();
    picture(&harness, "push-before");
    assert!(
        shows(&harness, "Would remove 1 song that only Other there has") && shows(&harness, "A - Two: right")
    );
    assert_eq!(calls(&client), [format!("--dry-run {LINE}")]);
    harness.click(Role::Button, "Push");
    assert_eq!(until_called(&client, &mut harness, "push")[0], LINE);
}

#[test]
fn a_push_says_what_was_corrected_and_left_out_and_why() {
    let (client, mut harness) = start();
    client.answers.lock().unwrap().push(("push".into(), pushed(Some(true))));
    ask(&mut harness);
    harness.click(Role::Button, "Push");
    until(&mut harness, "Pushed 2 songs");
    assert!(shows(&harness, "1 had a wrong video before. 1 song left out."));
    harness.settle();
    harness.click(Role::Button, "Details");
    harness.settle();
    picture(&harness, "push-after");
    assert!(shows(&harness, "2 of 3 songs pushed."));
    assert!(
        shows(&harness, "ليل - قمر") && shows(&harness, "no video with the same title, artist and length")
    );
    assert!(!shows(&harness, "YouTube does not show"));
    harness.click(Role::Button, "Had a wrong video before, corrected: 1");
    harness.settle();
    assert!(shows(&harness, "A - Two"));
}

#[test]
fn songs_that_youtube_does_not_show_yet_are_not_called_missing() {
    let (client, mut harness) = start();
    client.answers.lock().unwrap().push(("push".into(), pushed(Some(false))));
    ask(&mut harness);
    harness.click(Role::Button, "Push");
    until(&mut harness, "YouTube does not show all of them yet.");
    harness.settle();
    harness.click(Role::Button, "Details");
    harness.settle();
    assert!(shows(&harness, "The next push or pull looks again."));
}

#[test]
fn a_push_that_fails_says_why() {
    let (client, mut harness) = start();
    client.answers.lock().unwrap().push(("push".into(), json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "MusicctlError", "message": "Nothing was changed: too many songs", "exit_code": 1}})));
    ask(&mut harness);
    harness.click(Role::Button, "Push");
    until(&mut harness, "Nothing was changed: too many songs");
}

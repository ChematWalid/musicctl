//! Every problem of the library, and of other places, has its next step close to it.

use cpui::Key;

use super::features::{answer, recent, until};
use super::gallery::look_in_sizes;
use super::settings::{is_open, open_group, options};
use super::*;

const LINKS: &str = "The repair makes the links again.";
const ENTRIES: &str = "The repair takes these songs off the playlist, which can be undone.";
const FIX: &str = "Fix 2 problems…";

fn finding(check: &str, severity: &str, message: &str, more: Value) -> Value {
    let mut all = json!({"check": check, "severity": severity, "message": message, "subject": "", "fixable": false,
                         "song": null, "action": "", "advice": "", "setting": ""});
    for (name, value) in more.as_object().unwrap() {
        all[name] = value.clone();
    }
    all
}

fn twice(files: &str) -> Value {
    let more = json!({"subject": files, "action": "find_duplicates", "advice": "Only the names are alike."});
    finding("duplicates", "warning", &format!("These files may be the same song: {files}"), more)
}

fn all_kinds() -> Value {
    json!([
        finding(
            "orphans",
            "info",
            "14 songs are in no playlist: a.mp3",
            json!({"action": "prune_orphans",
            "advice": "Add them to a playlist to keep them."})
        ),
        twice("Harbour (1).mp3 | Harbour.mp3"),
        twice("Bahr (Official Audio).mp3 | Bahr.mp3"),
        finding(
            "playlist-links",
            "warning",
            "The folder of Mix does not match its playlist: 1 link is missing.",
            json!({"fixable": true, "advice": LINKS})
        ),
        finding(
            "playlist-entries",
            "error",
            "Gym has 2 songs whose files are gone: x.mp3, y.mp3",
            json!({"fixable": true, "advice": ENTRIES})
        ),
        finding(
            "binaries",
            "warning",
            "Playlists for MPD are on, but rmpc is not installed.",
            json!({"action": "edit_settings", "setting": "watch.players"})
        ),
        finding(
            "binaries",
            "error",
            "ffmpeg is not installed. It is needed for new songs.",
            json!({"action": "install_programs"})
        ),
        finding("lost-links", "warning", "1 song cannot be played.", json!({"advice": "Connect the disk."})),
        finding("lock", "info", "Something is changing the library now.", json!({"action": "show_activity"})),
    ])
}

/// The tab Problems after a check that found these.
fn checked(findings: &Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "config options", options(&[]));
    harness.app.shared.options.reload();
    answer(&client, "doctor", json!({"findings": findings}));
    open_tool(&mut harness, "Maintenance");
    harness.click(Role::Tab, "Problems");
    harness.settle();
    harness.click(Role::Button, "Check");
    draw_until(&mut harness, "the check", |harness| harness.app.model.upkeep.health.value.is_some());
    harness.settle();
    calls(&client);
    (client, harness)
}

fn buttons(harness: &Harness<Gui>, name: &str) -> usize {
    harness.all(Role::Button).iter().filter(|it| it.name() == Some(name)).count()
}

fn focused(harness: &Harness<Gui>) -> String {
    harness.focused().and_then(|it| it.name().map(str::to_owned)).unwrap_or_default()
}

fn refuse(client: &Fake, line: &str, error: Value) {
    let refused = json!({"ok": false, "data": null, "error": error, "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, (line.into(), refused));
}

#[test]
fn each_kind_has_one_button_close_to_it_and_errors_come_first() {
    let (_, mut harness) = checked(&all_kinds());
    look_in_sizes(&mut harness, "findings");
    harness.resize(1366, 1400);
    harness.settle();
    for name in [
        FIX,
        "Show the programs",
        "Open Settings",
        "Look for duplicates",
        "Show these songs",
        "Show what a sync would delete",
        "Show what runs",
    ] {
        assert_eq!(buttons(&harness, name), 1, "{name}");
    }
    for text in [LINKS, ENTRIES, "Connect the disk.", "These files may be the same song:", "Needs you"] {
        assert!(shows(&harness, text), "{text}");
    }
    let alerts: Vec<_> = harness.all(Role::Alert).iter().map(|it| it.rect()).collect();
    assert_eq!(alerts.len(), 8, "both duplicates are in one: {alerts:?}");
    for name in ["Show the programs", "Open Settings", "Look for duplicates", "Show these songs"] {
        let button = harness.get(Role::Button, name).rect();
        let above = alerts.iter().map(|it| button.y - it.bottom()).filter(|gap| *gap >= 0.0);
        let below = alerts.iter().map(|it| it.y - button.bottom()).filter(|gap| *gap >= 0.0);
        let (above, below) = (above.fold(f32::MAX, f32::min), below.fold(f32::MAX, f32::min));
        let has_advice = name != "Show the programs" && name != "Open Settings";
        assert!(has_advice || above < below, "{name}: {above} above, {below} below");
    }
    let place = |name: &str| harness.get(Role::Button, name).rect().y;
    assert!(place(FIX) < place("Show the programs") && place("Show the programs") < place("Open Settings"));
}

#[test]
fn a_finding_about_a_setting_opens_that() {
    let (_, mut harness) = checked(&json!([all_kinds()[5]]));
    harness.click(Role::Button, "Open Settings");
    draw_until(&mut harness, "the setting", |harness| is_open(harness, "Playback"));
}

#[test]
fn songs_in_no_playlist_are_shown_to_be_kept() {
    let (_, mut harness) = checked(&json!([all_kinds()[0]]));
    harness.click(Role::Button, "Show these songs");
    draw_until(&mut harness, "the songs", |harness| harness.app.page == Page::Tracks);
    until(&mut harness, "songs · in no playlist");
    assert!(harness.app.browse.filter.in_no_playlist);
}

#[test]
fn a_repair_says_what_it_does_and_cancelling_changes_nothing() {
    let (client, mut harness) = checked(&all_kinds());
    harness.click(Role::Button, FIX);
    until(&mut harness, "Fix 2 problems?");
    harness.settle();
    assert!(shows(&harness, &format!("{ENTRIES}\n{LINKS}")));
    picture(&harness, "findings-question");
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert_eq!(calls(&client), Vec::<String>::new());
    assert_eq!(focused(&harness), FIX);
}

#[test]
fn after_a_repair_it_looks_again() {
    let (client, mut harness) = checked(&all_kinds());
    answer(&client, "doctor", json!({"findings": []}));
    answer(&client, "doctor --fix", json!({"findings": [], "fixed": {"playlist-links": 1}}));
    harness.click(Role::Button, FIX);
    harness.settle();
    harness.click(Role::Button, "Fix 2 problems");
    until(&mut harness, "No problems");
    harness.settle();
    let asked: Vec<_> = calls(&client).into_iter().filter(|line| line.starts_with("doctor")).collect();
    assert_eq!(asked, ["doctor --fix", "doctor"]);
    assert_eq!(focused(&harness), "Check", "its button is gone");
}

#[test]
fn a_repair_that_fails_says_so_and_the_problem_stays() {
    let (client, mut harness) = checked(&all_kinds());
    let why = "Another run is changing the library.";
    refuse(&client, "doctor --fix", json!({"type": "LibraryBusyError", "message": why, "exit_code": 1}));
    harness.click(Role::Button, FIX);
    harness.settle();
    harness.click(Role::Button, "Fix 2 problems");
    until(&mut harness, why);
    wait(&mut harness, |gui| !gui.model.upkeep.health.loading);
    harness.settle();
    assert_eq!(buttons(&harness, FIX), 1);
}

#[test]
fn a_check_says_when_it_is_old() {
    let old = "Something changed since this check.";
    let (client, mut harness) = checked(&all_kinds());
    assert!(!shows(&harness, old));
    for (command, is_old) in [("doctor", false), ("duplicates", false), ("sync spotify", true)] {
        client.say(json!({"type": "activity", "entry": recent("9", 0.0, command, "Something", Value::Null)}));
        wait(&mut harness, |gui| gui.shared.activity.value.iter().flatten().any(|it| it.command == command));
        harness.settle();
        assert_eq!(shows(&harness, old), is_old, "{command}");
    }
    harness.click(Role::Button, "Check");
    draw_until(&mut harness, "a new check", |harness| !shows(harness, old));
}

#[test]
fn a_search_for_duplicates_says_what_was_compared() {
    let (client, mut harness) = checked(&json!([twice("A.mp3 | A (1).mp3")]));
    let pairs = json!([["A.mp3", "A (1).mp3"]]);
    let found = json!({"groups": [], "merged": {}, "trash": "", "failed": ["B.mp3"], "different_audio": pairs,
                       "by_sound": true});
    answer(&client, "duplicates", found);
    harness.click(Role::Button, "Look for duplicates");
    until(&mut harness, "No duplicates");
    harness.settle();
    picture(&harness, "findings-duplicates");
    for text in [
        "version, length and sound",
        "but sound different, so both stay",
        "A.mp3 | A (1).mp3",
        "B.mp3 was not merged. Another program may be using it.",
    ] {
        assert!(shows(&harness, text), "{text}");
    }
}

#[test]
fn a_login_that_fails_leads_to_what_it_needs() {
    let (client, mut harness) = start();
    answer(&client, "auth status", json!([{"service": "ytmusic", "state": "disconnected"}]));
    answer(&client, "auth ytmusic --start", json!({"instructions": ""}));
    harness.click(Role::Link, "Settings");
    open_group(&mut harness, "Accounts");
    until(&mut harness, "Not connected");
    harness.settle();
    harness.click(Role::Button, "Log in to YouTube Music");
    until(&mut harness, "5. Come back");
    harness.settle();
    let why = "ytmusicapi is not installed.";
    refuse(
        &client,
        "auth ytmusic",
        json!({"type": "ProgramMissingError", "message": why, "exit_code": 1,
        "action": "install_programs"}),
    );
    harness.click(Role::PasswordInput, "What you copied");
    harness.type_text("made-up");
    harness.click(Role::Button, "Finish");
    until(&mut harness, why);
    harness.settle();
    picture(&harness, "findings-login");
    harness.click(Role::Button, "Show the programs");
    draw_until(&mut harness, "the programs", |harness| harness.app.page == Page::Programs);
}

#[test]
fn a_plugin_that_cannot_be_used_leads_to_its_folder() {
    let (client, mut harness) = start();
    let files = json!([{"file": "mine.py", "problem": "line 3: invalid syntax", "adds": {}}]);
    answer(
        &client,
        "plugins",
        json!({"directory": "/home/me/plugins", "state": "loaded", "problem": "", "files": files}),
    );
    open_tool(&mut harness, "Maintenance");
    harness.click(Role::Tab, "Plugins");
    until(&mut harness, "mine.py: line 3: invalid syntax");
    harness.settle();
    assert_eq!(buttons(&harness, "Open the folder"), 1);
}

#[test]
fn a_missing_song_with_nothing_close_can_be_added_by_its_link() {
    let song = json!({"song": "Mira - Bahr", "why": "No result is it.", "url": "", "playlist": "Mix", "command": "",
                      "artist": "Mira", "title": "Bahr"});
    let missing = finding("missing-songs", "warning", "Mira - Bahr: …", json!({"song": song}));
    let (_, mut harness) = checked(&json!([missing]));
    assert!(shows(&harness, "If you know its link, you can add it yourself."));
    harness.click(Role::Button, "Add a song: Mira - Bahr");
    draw_until(&mut harness, "the page", |harness| harness.app.page == Page::Discover);
    harness.key(Key::Escape);
}

//! What only the terminal could do once: earlier versions, previews, privacy, all sync settings, and
//! counting plays.

use super::features::{answer, until, until_called};
use super::*;
use crate::args;
use crate::nav::Command;
use crate::state::message::message;
use crate::state::shared::Undo;

fn previews(client: &Fake, line: &str, would: Value) {
    let envelope = json!({"ok": true, "data": {}, "error": null, "meta": {"warnings": [], "would": would}});
    client.answers.lock().unwrap().insert(0, (line.into(), envelope));
}

fn exchange() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Tab, "Push and pull");
    harness.settle();
    (client, harness)
}

#[test]
fn an_earlier_version_is_chosen_and_that_can_be_undone() {
    let (client, mut harness) = start();
    let old = json!({"id": "20261201T1", "until": "2026-12-01T14:03:05+01:00", "tracks": 7,
                     "change": "2 songs added"});
    answer(&client, "undo --list -- Mix", json!({"playlist": "Mix", "versions": [old]}));
    harness.click(Role::Button, "More");
    harness.click(Role::MenuItem, "Earlier versions…");
    until(&mut harness, "Until Tuesday 1 December, 14:03");
    assert!(shows(&harness, "Earlier versions of Mix") && shows(&harness, "7 songs · then: 2 songs added"));
    calls(&client);
    let back = "undo --to=20261201T1 -- Mix";
    *client.held.lock().unwrap() = Some(back.into());
    harness.click(Role::Button, "Go back to the version until Tuesday 1 December, 14:03");
    while client.calls.lock().unwrap().is_empty() {
        harness.frame();
    }
    assert!(harness.find(Role::Button, "Undo").is_none(), "nothing was changed yet");
    *client.held.lock().unwrap() = None;
    assert_eq!(until_called(&client, &mut harness, "undo"), [back]);
    assert!(!shows(&harness, "Earlier versions of Mix"), "the dialog is closed");
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo"), ["undo -- Mix"]);
}

/// The message with `text` is where it stays, although the window rests now.
pub fn is_in_place(harness: &mut Harness<Gui>, text: &str) {
    let place = |harness: &Harness<Gui>| {
        let all = [Role::Status, Role::Alert].into_iter().flat_map(|role| harness.all(role));
        let mut found = all.filter(|it| it.name().is_some_and(|name| name.contains(text)));
        found.next().unwrap_or_else(|| panic!("no message: {text}")).rect()
    };
    let before = place(harness);
    (0..3).for_each(|_| drop(harness.frame()));
    assert_eq!(place(harness), before, "{text}");
}

#[test]
fn a_message_that_comes_alone_is_seen_and_clicked() {
    let (client, mut harness) = start();
    harness.settle();
    calls(&client);
    // Nothing else that came would have the window drawn again.
    let (sender, inbox) = std::sync::mpsc::channel::<Task>();
    let usual = std::mem::replace(&mut harness.app.inbox, inbox);
    harness.app.shared.undo = Some(Undo::Playlist("Mix".into()));
    sender.send(Box::new(|_, ui| drop(message(ui, "Changed").action("Undo", Command::Undo)))).unwrap();
    harness.settle();
    harness.app.inbox = usual;
    is_in_place(&mut harness, "Changed");
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo"), ["undo -- Mix"]);
}

#[test]
fn a_message_that_the_window_itself_shows_is_seen_at_once() {
    let (_, mut harness) = start();
    harness.settle();
    let like = keymap().keys(Command::Like).next().unwrap();
    harness.shortcut(like);
    harness.settle();
    is_in_place(&mut harness, "Nothing is playing");

    let (_, mut harness) = start();
    harness.settle();
    choose(&mut harness, 0, "Copy artist and title");
    harness.settle();
    is_in_place(&mut harness, "Copied");

    let (_, mut harness) = start();
    harness.settle();
    harness.app.shared.error = Some("No network".into());
    harness.settle();
    is_in_place(&mut harness, "That did not work");
}

#[test]
fn a_playlist_that_never_changed_has_no_versions() {
    let (client, mut harness) = start();
    answer(&client, "undo --list -- Mix", json!({"playlist": "Mix", "versions": []}));
    harness.click(Role::Button, "More");
    harness.click(Role::MenuItem, "Earlier versions…");
    until(&mut harness, "No earlier versions");
    harness.click(Role::Button, "Close");
    harness.settle();
    assert!(!shows(&harness, "No earlier versions"));
}

#[test]
fn a_preview_lists_what_would_change_and_changes_nothing() {
    let (client, mut harness) = start();
    let would = json!([
        {"what": "download 2 songs", "items": ["Zeta - New", "Zeta - Newer"], "deletes": false},
        {"what": "delete the playlist Gone", "items": [], "deletes": true}
    ]);
    previews(&client, "--dry-run sync", would);
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Button, "Preview: Sync everything");
    until(&mut harness, "Would delete the playlist Gone");
    assert!(shows(&harness, "Would download 2 songs") && shows(&harness, "Zeta - Newer"));
    assert!(shows(&harness, "Nothing was changed yet."));
    assert_eq!(calls(&client), ["--dry-run sync"]);

    previews(&client, "--dry-run sync -- spotify", json!([]));
    harness.click(Role::Button, "Preview: Only Spotify");
    until(&mut harness, "Nothing would change.");
    assert!(!shows(&harness, "Would download 2 songs"), "one at a time");

    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.preview.of(&args!["sync", "--", "spotify"]).is_none());
}

#[test]
fn a_preview_that_fails_says_why() {
    let (client, mut harness) = start();
    let failed = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "MusicctlError", "message": "No network", "exit_code": 1}});
    client.answers.lock().unwrap().push(("--dry-run sync".into(), failed));
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Button, "Preview: Sync everything");
    until(&mut harness, "No network");
}

#[test]
fn a_push_is_private_unless_the_user_says_otherwise() {
    let (client, mut harness) = exchange();
    harness.click(Role::Button, "Push all");
    harness.settle();
    assert!(shows(&harness, "Only you can see those that are new there."));
    harness.click(Role::Button, "Push");
    assert_eq!(until_called(&client, &mut harness, "push"), ["push ytmusic --privacy=PRIVATE --all"]);

    harness.click(Role::ComboBox, "Who can see new playlists");
    harness.settle();
    harness.click(Role::ListBoxOption, "Public");
    harness.settle();
    harness.click(Role::Button, "Preview: Push all");
    let lines = until_called(&client, &mut harness, "--dry-run");
    assert_eq!(lines, ["--dry-run push ytmusic --privacy=PUBLIC --all"]);
}

#[test]
fn a_preview_of_a_pull_has_its_choices() {
    let (client, mut harness) = exchange();
    harness.click(Role::CheckBox, "Also remove songs that were removed there");
    harness.settle();
    previews(&client, "--dry-run pull", json!([{"what": "remove 1 song from Mix", "deletes": true}]));
    harness.click(Role::Button, "Preview: Pull");
    until(&mut harness, "Would remove 1 song from Mix");
    assert_eq!(calls(&client), ["--dry-run pull --remove -- ytmusic"]);
    harness.click(Role::CheckBox, "Also remove songs that were removed there");
    harness.settle();
    assert!(!shows(&harness, "Would remove 1 song"), "it was about another pull");
}

#[test]
fn repairs_and_merges_have_a_preview() {
    let (client, mut harness) = start();
    open_tool(&mut harness, "Maintenance");
    harness.click(Role::Tab, "Problems");
    let finding = json!({"severity": "warning", "message": "Mix: 1 missing file", "fixable": true});
    answer(&client, "doctor", json!({"findings": [finding]}));
    harness.click(Role::Button, "Check");
    until(&mut harness, "Fix 1…");
    previews(
        &client,
        "--dry-run doctor",
        json!([{"what": "fix 1 problem", "items": ["Mix: 1 missing file"]}]),
    );
    harness.click(Role::Button, "Preview: Fix");
    until(&mut harness, "Would fix 1 problem");

    harness.click(Role::Tab, "Duplicates");
    let groups = json!([{"keep": "a.mp3", "others": ["b.mp3"]}]);
    answer(&client, "duplicates", json!({"groups": groups, "merged": {}, "trash": "", "failed": []}));
    harness.click(Role::Button, "Look for duplicates");
    until(&mut harness, "Merge all…");
    previews(
        &client,
        "--dry-run duplicates",
        json!([{"what": "move 1 file to the trash folder", "deletes": true}]),
    );
    harness.click(Role::Button, "Preview: Merge all");
    until(&mut harness, "Would move 1 file to the trash folder");
    let expected = ["doctor", "--dry-run doctor --fix", "duplicates", "--dry-run duplicates --merge"];
    assert_eq!(calls(&client), expected);
}

fn settings(client: &Fake, harness: &mut Harness<Gui>) {
    settings_with(client, harness, json!({}));
}

/// The settings page over this config file.
fn settings_with(client: &Fake, harness: &mut Harness<Gui>, config: Value) {
    answer(client, "config show", config);
    harness.resize(1200, 3000); // all options at once
    harness.click(Role::Link, "Settings");
    until(harness, "for players that sort by name");
    harness.settle();
    calls(client);
}

#[test]
fn each_switch_of_the_sync_writes_its_key_and_what_deletes_asks() {
    let (client, mut harness) = start();
    settings(&client, &mut harness);
    for (label, key) in [
        ("Follow my Liked Songs on Spotify too", "spotify.include_liked"),
        ("Number the songs in these folders", "sync.playlist_numbering"),
    ] {
        harness.click(Role::Switch, label);
        let lines = until_called(&client, &mut harness, "config set");
        assert!(lines.contains(&format!("config set -- {key} true")), "{lines:?}");
    }
    for (label, key) in [
        ("Delete songs that are in no playlist", "sync.prune_orphans"),
        ("Delete playlists that were deleted there", "sync.remove_deleted_playlists"),
    ] {
        harness.click(Role::Switch, label);
        harness.settle();
        assert!(calls(&client).iter().all(|line| !line.starts_with("config set")), "{label} asks first");
        harness.click(Role::Button, "Cancel");
        harness.settle();
        harness.click(Role::Switch, label);
        harness.settle();
        harness.click(Role::Button, "Turn on");
        let lines = until_called(&client, &mut harness, "config set");
        assert_eq!(lines[0], format!("config set -- {key} true"));
    }
    harness.click(Role::ComboBox, "Folders of playlists");
    harness.settle();
    harness.click(Role::ListBoxOption, "None, only playlist files");
    let lines = until_called(&client, &mut harness, "config set");
    assert_eq!(lines[0], "config set -- sync.link_mode \"m3u\"");
}

fn service(enabled: bool, running: bool, elsewhere: bool, ok: Value) -> Value {
    json!({"name": "watch", "enabled": enabled, "own": false, "running": running, "elsewhere": elsewhere,
           "ok": ok})
}

#[test]
fn counting_begins_only_with_a_click() {
    let (client, mut harness) = start();
    answer(&client, "timer status watch", service(false, false, false, Value::Null));
    settings(&client, &mut harness);
    until(&mut harness, "Not counting.");
    assert!(calls(&client).iter().all(|line| !line.starts_with("timer")));
    answer(&client, "timer status watch", service(true, true, false, true.into()));
    harness.click(Role::Switch, "Count what I listen to");
    let lines = until_called(&client, &mut harness, "timer enable");
    assert_eq!(lines[0], "timer enable watch");
    until(&mut harness, "Counting now.");
    assert!(!shows(&harness, "The statistics use other plays now."), "all plays are used");
    answer(&client, "timer status watch", service(false, false, false, Value::Null));
    harness.click(Role::Switch, "Count what I listen to");
    assert_eq!(until_called(&client, &mut harness, "timer disable")[0], "timer disable watch");
}

#[test]
fn it_says_when_the_statistics_leave_out_what_is_counted() {
    let (client, mut harness) = start();
    answer(&client, "timer status watch", service(true, true, false, true.into()));
    settings_with(&client, &mut harness, json!({"history": {"source": "cliamp"}}));
    until(&mut harness, "The statistics use other plays now.");
}

#[test]
fn it_says_how_it_is_with_the_counting() {
    let (client, mut harness) = start();
    answer(&client, "timer status watch", service(false, true, true, Value::Null));
    settings(&client, &mut harness);
    until(&mut harness, "that you started yourself.");
    for (now, words) in [
        (service(true, true, true, true.into()), "This one waits until that ends."),
        (service(true, false, false, false.into()), "On, but it does not run."),
        (service(true, false, false, true.into()), "Starting…"),
    ] {
        answer(&client, "timer status watch", now);
        harness.app.counting.service.reload();
        until(&mut harness, words);
    }
    // It looks again by itself.
    answer(&client, "timer status watch", service(true, true, false, true.into()));
    until(&mut harness, "Counting now.");
}

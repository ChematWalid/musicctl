//! Newer versions of musicctl: told, shown, fetched and put in place, and nothing of it by surprise.

use cpui::{App, Key, Window as WindowId};

use super::features::{answer, recent, start_smart, until, until_called};
use super::player::report;
use super::settings::{open_group, options};
use super::suggestions::{hold, job};
use super::*;
use crate::state::news::VERSION;
use crate::state::updates::MODE;
use crate::state::window::WhenClosed;

const CHECK: &str = "update check";
const NEW: &str = "musicctl 0.9.0 is available";
const READY: &str = "musicctl 0.9.0 is ready";
const NOTES: &str = include_str!("notes.md");

/// What `musicctl update check` says about a newer version, with these `changes`.
pub fn update(changes: Value) -> Value {
    let mut all = json!({"installed": "0.4.0", "newest": "0.9.0", "is_newer": true, "skipped": false,
        "notes": NOTES, "url": "https://github.com/ChematWalid/musicctl/releases/tag/v0.9.0",
        "published": "2027-01-10T08:00:00Z", "size": 17_785_009, "ready": false, "kind": "uv", "possible": true,
        "why_not": "", "checked": "2027-01-10T09:00:00+00:00", "looked": true, "mode": "ask", "failed": ""});
    all.as_object_mut().unwrap().extend(changes.as_object().unwrap().clone());
    all
}

/// The GUI after its first look, which gave `found`.
fn looked(found: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, CHECK, found);
    look(&mut harness);
    (client, harness)
}

/// Lets the time pass until the next look, and waits for its answer.
fn look(harness: &mut Harness<Gui>) {
    let before = harness.app.model.updates.now.value.is_some();
    harness.advance(Duration::from_secs(if before { 60 * 60 } else { 6 }));
    harness.frame();
    draw_until(harness, "an answer", |harness| {
        let now = &harness.app.model.updates.now;
        !now.loading && now.value.is_some()
    });
    harness.settle();
}

fn see(harness: &mut Harness<Gui>) {
    until(harness, NEW);
    harness.click(Role::Button, "See");
    draw_until(harness, "the dialog", |harness| harness.find(Role::Button, "Later").is_some());
    harness.settle();
}

fn unfold(harness: &mut Harness<Gui>) {
    harness.click(Role::Button, "What is new");
    draw_until(harness, "the notes", |harness| harness.find(Role::Heading, "Themes").is_some());
    harness.settle();
}

fn has(harness: &Harness<Gui>, button: &str) -> bool {
    harness.find(Role::Button, button).is_some()
}

fn installs(client: &Fake) -> Vec<String> {
    calls(client).into_iter().filter(|line| line.starts_with("apart: ")).collect()
}

fn restart_line() -> String {
    format!("apart: update install --after {} --open-gui", std::process::id())
}

fn end_job(client: &Fake, harness: &mut Harness<Gui>, data: Value) {
    let number = harness.app.shared.jobs.all()[0].number;
    let envelope = json!({"ok": true, "data": data, "error": null, "meta": {"warnings": []}});
    client.say(json!({"type": "finished", "job": number, "envelope": envelope}));
    wait(harness, |gui| gui.model.updates.getting().is_none());
}

/// Settings, Updates, when the last look gave `found`.
fn page(found: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "config options", options(&[]));
    answer(&client, CHECK, found);
    harness.app.shared.options.reload();
    harness.click(Role::Link, "Settings");
    open_group(&mut harness, "Updates");
    wait(&mut harness, |gui| gui.model.updates.now.value.is_some());
    (client, harness)
}

/// In all the looks and sizes that it has to be good in.
pub fn pictures(harness: &mut Harness<Gui>, name: &str, mut check: impl FnMut(&mut Harness<Gui>)) {
    for (size, scale) in [((1200, 760), 1.0), ((900, 480), 1.0), ((900, 480), 1.6), ((1200, 760), 1.6)] {
        for (side, theme) in
            [("light", theme::light(Tint::default())), ("dark", theme::dark(Tint::default()))]
        {
            harness.resize(size.0, size.1);
            harness.ctx.set_system_text_scale(scale);
            harness.ctx.set_theme(theme);
            harness.settle();
            picture(harness, &format!("{name}-{}-{scale}-{side}", size.0));
            check(harness);
        }
    }
}

#[test]
fn it_looks_a_moment_after_the_start_and_then_again_and_again() {
    let (client, mut harness) = start();
    let looks = || *client.looks.lock().unwrap();
    harness.advance(Duration::from_secs(2));
    harness.settle();
    assert_eq!(looks(), 0, "the start has enough to do");
    look(&mut harness);
    assert_eq!(looks(), 1);
    harness.advance(Duration::from_secs(10 * 60));
    harness.settle();
    assert_eq!(looks(), 1);
    look(&mut harness);
    assert_eq!(looks(), 2, "the GUI may be open for days");
}

#[test]
fn a_newer_version_is_told_once_a_day() {
    let (_, mut harness) = looked(update(json!({})));
    until(&mut harness, NEW);
    pictures(&mut harness, "update-message", |_| {});
    harness.click(Role::Button, "Close the message");
    look(&mut harness);
    assert!(!shows(&harness, NEW), "not again on the same day");
    harness.app.model.window.state.update_told.as_mut().unwrap().1 -= 25.0 * 3600.0;
    look(&mut harness);
    assert!(shows(&harness, NEW));
}

#[test]
fn nothing_is_said_without_a_newer_version_or_about_a_skipped_one() {
    for found in [json!({"is_newer": false, "newest": "0.4.0"}), json!({"skipped": true})] {
        let (_, harness) = looked(update(found.clone()));
        assert!(!has(&harness, "See") && !has(&harness, "Restart now"), "{found}");
    }
}

#[test]
fn the_dialog_shows_what_is_new_and_its_buttons_are_in_sight() {
    let (_, mut harness) = looked(update(json!({})));
    see(&mut harness);
    assert!(shows(&harness, "10 January 2027 · 17 MB · You have 0.4.0"));
    assert!(!shows(&harness, "Themes"), "the notes are folded");
    pictures(&mut harness, "update-question", |_| {});
    harness.resize(1200, 760);
    harness.ctx.set_system_text_scale(1.0);
    harness.settle();
    unfold(&mut harness);
    pictures(&mut harness, "update-dialog", |harness| {
        for name in ["Skip this version", "Later", "Update now"] {
            let (button, window) = (harness.get(Role::Button, name).rect(), harness.app.window.state.size);
            assert!(
                button.bottom() <= window.1 && button.right() <= window.0,
                "{name}: {button:?} {window:?}"
            );
        }
    });
    harness.click(Role::Button, "Later");
    harness.settle();
    assert!(!has(&harness, "Later"));
}

#[test]
fn the_dialog_is_used_with_the_keyboard() {
    let (_, mut harness) = looked(update(json!({})));
    see(&mut harness);
    harness.resize(900, 480);
    harness.settle();
    let focused = |harness: &Harness<Gui>| harness.focused().and_then(|it| it.name().map(str::to_owned));
    for name in ["What is new", "Skip this version", "Later", "Update now"] {
        harness.key(Key::Tab);
        harness.settle();
        assert_eq!(focused(&harness).as_deref(), Some(name));
    }
    harness.key(Key::Escape);
    harness.settle();
    assert!(!has(&harness, "Later"));
}

#[test]
fn a_skipped_version_is_not_told_again() {
    let (client, mut harness) = looked(update(json!({})));
    see(&mut harness);
    calls(&client);
    answer(&client, CHECK, update(json!({"skipped": true})));
    harness.click(Role::Button, "Skip this version");
    assert_eq!(until_called(&client, &mut harness, "update skip"), ["update skip 0.9.0"]);
    until(&mut harness, "Skipped musicctl 0.9.0");
    wait(&mut harness, |gui| gui.model.updates.now.value.as_ref().unwrap().skipped);
    assert!(!has(&harness, "Later") && !shows(&harness, NEW));
}

#[test]
fn an_update_is_downloaded_and_then_the_gui_closes_for_it() {
    let (client, mut harness) = looked(update(json!({})));
    client.own_player(Some("mpv"));
    report(&client, &mut harness, json!({}));
    see(&mut harness);
    calls(&client);
    hold(&client);
    harness.click(Role::Button, "Update now");
    job(&mut harness, |job| job.entry.is_some());
    client.say(json!({"type": "progress", "job": 1, "done": 42, "total": 100, "message": ""}));
    until(&mut harness, "Downloading… 42 %");
    picture(&harness, "update-download");
    assert_eq!(calls(&client), ["update get"], "nothing is put in place yet");
    end_job(&client, &mut harness, update(json!({"ready": true})));
    let calls = until_called(&client, &mut harness, "apart: ");
    assert_eq!(calls.iter().filter(|line| line.starts_with("apart")).collect::<Vec<_>>(), [&restart_line()]);
    assert!(client.owned.lock().unwrap().is_none(), "the music goes on");
    assert!(harness.app.window.state.left_playing.is_some(), "and the next GUI takes it over");
}

#[test]
fn a_download_can_be_cancelled_and_nothing_restarts() {
    let (client, mut harness) = looked(update(json!({})));
    see(&mut harness);
    hold(&client);
    harness.click(Role::Button, "Update now");
    job(&mut harness, |job| job.entry.is_some());
    harness.frame();
    let cancel = harness.all(Role::Button).into_iter().rfind(|it| it.name() == Some("Cancel"));
    harness.click_at(cancel.expect("in the dialog").center());
    until(&mut harness, "Cancelling…");
    let error = json!({"type": "JobCancelled", "message": "Cancelled.", "exit_code": 130});
    let envelope = json!({"ok": false, "data": null, "error": error, "meta": {"warnings": []}});
    client.say(json!({"type": "finished", "job": 1, "envelope": envelope}));
    draw_until(&mut harness, "the choice", |harness| has(harness, "Update now"));
    assert!(installs(&client).is_empty());
    assert!(harness.app.model.updates.problem.is_none(), "it is no fault");
}

#[test]
fn a_failed_download_says_why_and_can_be_tried_again() {
    let (client, mut harness) = looked(update(json!({})));
    let error = json!({"type": "MusicctlError", "message": "No connection to GitHub.", "exit_code": 1});
    let failed = json!({"ok": false, "data": null, "error": error, "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, ("update get".into(), failed));
    see(&mut harness);
    harness.click(Role::Button, "Update now");
    until(&mut harness, "No connection to GitHub.");
    harness.settle();
    picture(&harness, "update-failed-download");
    answer(&client, "update get", update(json!({"ready": true})));
    calls(&client);
    harness.click(Role::Button, "Try again");
    until_called(&client, &mut harness, "update get");
}

#[test]
fn a_wanted_update_that_waits_is_put_in_place_when_the_gui_closes() {
    let (client, mut harness) = looked(update(json!({"ready": true})));
    answer(
        &client,
        "activity",
        json!([{"at": "2026-01-02T03:04:05+00:00", "id": "9", "origin": "timer",
        "command": "sync", "title": "Sync everything", "seconds": 2.0, "state": "running"}]),
    );
    harness.app.shared.activity.reload();
    wait(&mut harness, |gui| gui.shared.at_work(None).is_some());
    see(&mut harness);
    harness.click(Role::Button, "Update after that");
    until(&mut harness, "The GUI restarts when “Sync everything” has ended.");
    assert!(harness.app.close_requested(WindowId::MAIN));
    assert_eq!(installs(&client), [format!("apart: update install --after {}", std::process::id())]);
}

/// Whoever goes on working is not interrupted by the restart.
#[test]
fn a_dialog_that_was_closed_asks_before_the_restart() {
    let (client, mut harness) = looked(update(json!({})));
    see(&mut harness);
    hold(&client);
    harness.click(Role::Button, "Update now");
    job(&mut harness, |job| job.entry.is_some());
    draw_until(&mut harness, "its button", |harness| has(harness, "Go on working"));
    harness.click(Role::Button, "Go on working");
    draw_until(&mut harness, "it is closed", |harness| !has(harness, "Go on working"));
    end_job(&client, &mut harness, update(json!({"ready": true})));
    until(&mut harness, READY);
    assert!(installs(&client).is_empty());
    harness.click(Role::Button, "Restart now");
    assert_eq!(until_called(&client, &mut harness, "apart: "), [restart_line()]);
}

#[test]
fn it_waits_for_what_runs_and_says_what_that_is() {
    let (client, mut harness) = looked(update(json!({"ready": true})));
    answer(
        &client,
        "activity",
        json!([{"at": "2026-01-02T03:04:05+00:00", "id": "9", "origin": "timer",
        "command": "sync", "title": "Sync everything", "seconds": 2.0, "state": "running"}]),
    );
    harness.app.shared.activity.reload();
    wait(&mut harness, |gui| gui.shared.at_work(None).is_some());
    see(&mut harness);
    until(&mut harness, "“Sync everything” still runs.");
    picture(&harness, "update-waits-offer");
    harness.click(Role::Button, "Update after that");
    until(&mut harness, "The GUI restarts when “Sync everything” has ended.");
    assert!(shows(&harness, "Close this to go on working. A message then offers the restart."));
    picture(&harness, "update-waits");
    harness.advance(Duration::from_secs(5));
    harness.frame();
    assert!(installs(&client).is_empty());
    answer(&client, "activity", json!([recent("9", 1.0, "sync", "Sync everything", Value::Null)]));
    harness.app.shared.activity.reload();
    assert!(until_called(&client, &mut harness, "apart: ").contains(&restart_line()));
}

#[test]
fn what_is_typed_is_named_before_it_is_lost() {
    let (client, mut harness) = start_smart();
    answer(&client, CHECK, update(json!({"ready": true, "mode": "auto"})));
    look(&mut harness);
    harness
        .app
        .model
        .smart
        .write(crate::state::smart::Rule { name: "Rap".into(), ..Default::default() }, false);
    harness.app.model.smart.draft.as_mut().unwrap().rule.limit = 7;
    harness.app.model.settings.drafts.texts.insert("paths.songs".into(), "/new".into());
    until(&mut harness, READY);
    calls(&client);
    harness.click(Role::Button, "Restart now");
    until(&mut harness, "this is lost: the changes of “Rap”, what is typed in Settings.");
    harness.settle();
    pictures(&mut harness, "update-unsaved", |harness| {
        let button = harness.get(Role::Button, "Update now").rect();
        assert!(button.bottom() <= harness.app.window.state.size.1, "{button:?}");
    });
    harness.resize(1200, 760);
    harness.settle();
    assert!(installs(&client).is_empty());
    harness.click(Role::Button, "Update now");
    until_called(&client, &mut harness, "apart: ");
}

const SAVES: &str = "config set -- recommend.daily_size 150";

/// The dialog is open, and musicctl refuses the number that somebody has just typed.
fn number_refused() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = looked(update(json!({"ready": true})));
    let error = json!({"type": "UsageError", "message": "The disk is full.", "exit_code": 2});
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []}, "error": error});
    client.answers.lock().unwrap().insert(0, ("config set".into(), refused));
    see(&mut harness);
    (client, harness)
}

/// Whoever is still typing it has it saved by the restart itself.
#[test]
fn a_number_that_is_refused_keeps_the_gui_open() {
    let (client, mut harness) = number_refused();
    harness.app.shared.send(Box::new(|model, ui| {
        let numbers = &mut model.settings.drafts.numbers;
        numbers.change("recommend.daily_size", 150, false);
        numbers.is_typed("recommend.daily_size");
        model.begin_update(ui);
    }));
    until(&mut harness, "The disk is full.");
    assert!(installs(&client).is_empty());
}

/// It is on its way when the update is wanted: its message would wait behind the dialog, and nobody would see it.
#[test]
fn a_change_that_is_refused_meanwhile_keeps_the_gui_open_and_says_why() {
    let (client, mut harness) = number_refused();
    *client.held.lock().unwrap() = Some(SAVES.into());
    harness.app.model.settings.drafts.numbers.change("recommend.daily_size", 150, true);
    draw_until(&mut harness, "it is being saved", |_| *client.waits.lock().unwrap() == 1);
    harness.frame();
    harness.click(Role::Button, "Update after that");
    until(&mut harness, "The GUI restarts when “A change” has ended.");
    *client.held.lock().unwrap() = None;
    until(&mut harness, "The disk is full.");
    harness.settle();
    assert!(has(&harness, "Try again") && installs(&client).is_empty());
}

#[test]
fn an_install_that_does_not_start_keeps_the_gui_open_and_says_why() {
    let (client, mut harness) = looked(update(json!({"ready": true})));
    *client.refuses.lock().unwrap() = Some("Cannot run musicctl: it is gone".into());
    see(&mut harness);
    harness.click(Role::Button, "Update now");
    until(&mut harness, "Cannot run musicctl: it is gone");
    assert!(has(&harness, "Try again"));
}

#[test]
fn by_itself_it_is_downloaded_and_put_in_place_when_the_gui_closes() {
    let (client, mut harness) = start();
    answer(&client, CHECK, update(json!({"mode": "auto"})));
    answer(&client, "update get", update(json!({"mode": "auto", "ready": true})));
    calls(&client);
    look(&mut harness);
    until(&mut harness, READY);
    assert!(shows(&harness, "It is put in place when you close the GUI and no music plays."));
    harness.settle();
    picture(&harness, "update-ready");
    assert_eq!(calls(&client), ["update get"]);
    assert!(harness.app.close_requested(WindowId::MAIN));
    let quiet = format!("apart: update install --after {} --if-idle", std::process::id());
    assert_eq!(installs(&client), [quiet]);
}

#[test]
fn nothing_is_put_in_place_at_the_end_unless_it_comes_by_itself() {
    for found in [
        json!({"ready": true}),
        json!({"mode": "auto", "ready": true, "skipped": true}),
        json!({"mode": "off"}),
    ] {
        let (client, mut harness) = looked(update(found.clone()));
        harness.app.model.window.state.when_closed = Some(WhenClosed::Stop);
        assert!(harness.app.close_requested(WindowId::MAIN));
        let calls = calls(&client);
        assert!(
            calls.iter().all(|line| !line.starts_with("apart") && line != "update get"),
            "{found}: {calls:?}"
        );
    }
}

#[test]
fn an_update_that_failed_is_told_once_and_can_be_tried_again() {
    let why = "The disk is full.";
    let (client, mut harness) = looked(update(json!({"failed": why, "ready": true, "looked": false})));
    until(&mut harness, "musicctl was not updated");
    assert!(shows(&harness, why) && shows(&harness, "You still have musicctl 0.4.0."));
    assert!(!shows(&harness, NEW), "one message is enough");
    picture(&harness, "update-failed");
    assert!(until_called(&client, &mut harness, "update seen").contains(&"update seen".to_owned()));
    harness.click(Role::Button, "Try again");
    assert_eq!(until_called(&client, &mut harness, "apart: "), [restart_line()]);
}

#[test]
fn where_it_is_not_possible_the_dialog_says_what_to_do() {
    let why = "This copy has changes of your own. Commit them, then try again.";
    let (_, mut harness) = looked(update(json!({"possible": false, "why_not": why, "mode": "auto"})));
    see(&mut harness);
    assert!(shows(&harness, why) && !has(&harness, "Update now"));
    pictures(&mut harness, "update-impossible", |harness| {
        let button = harness.get(Role::Button, "Later").rect();
        assert!(button.bottom() <= harness.app.window.state.size.1, "{button:?}");
    });
}

#[test]
fn the_page_has_one_clear_line_for_each_state() {
    let recently = {
        let entry = recent("1", 12.0, "", "", Value::Null);
        entry["at"].clone()
    };
    for (name, changes, words) in [
        (
            "newest",
            json!({"is_newer": false, "checked": recently}),
            "This is the newest version. Last checked: 12 minutes ago.",
        ),
        (
            "never",
            json!({"is_newer": false, "newest": "", "checked": ""}),
            "Not looked for a newer version yet.",
        ),
        ("newer", json!({}), NEW),
        ("skipped", json!({"skipped": true}), "musicctl 0.9.0 is available. You skipped it."),
        (
            "comes",
            json!({"mode": "auto", "ready": true}),
            "It is put in place when you close the GUI and no music plays.",
        ),
        ("ready", json!({"ready": true}), "musicctl 0.9.0 is ready. “Update…” restarts the GUI."),
        ("impossible", json!({"possible": false, "why_not": "Update it with pip."}), "Update it with pip."),
    ] {
        let (_, harness) = page(update(changes));
        assert!(shows(&harness, words), "{name}");
        assert!(!has(&harness, "See"), "{name}: the page says it already");
        assert_eq!(
            has(&harness, "Update…"),
            ["newer", "skipped", "comes", "ready"].contains(&name),
            "{name}"
        );
        picture(&harness, &format!("update-page-{name}"));
    }
}

/// The message has “Restart now”, so it comes when somebody leaves the page.
#[test]
fn the_page_says_that_it_is_ready_and_a_message_only_elsewhere() {
    let (client, mut harness) = page(update(json!({})));
    harness.click(Role::Button, "Update…");
    draw_until(&mut harness, "the dialog", |harness| has(harness, "Update now"));
    hold(&client);
    harness.click(Role::Button, "Update now");
    job(&mut harness, |job| job.entry.is_some());
    draw_until(&mut harness, "its button", |harness| has(harness, "Go on working"));
    harness.click(Role::Button, "Go on working");
    draw_until(&mut harness, "it is closed", |harness| !has(harness, "Go on working"));
    end_job(&client, &mut harness, update(json!({"ready": true})));
    until(&mut harness, "musicctl 0.9.0 is ready. “Update…” restarts the GUI.");
    harness.settle();
    assert!(!has(&harness, "Restart now"));
    harness.click(Role::Link, "Statistics");
    until(&mut harness, READY);
    assert!(has(&harness, "Restart now"));
}

#[test]
fn what_failed_is_said_once_on_the_page() {
    let why = "The disk is full.";
    let (client, mut harness) = page(update(json!({"failed": why})));
    until(&mut harness, why);
    until_called(&client, &mut harness, "update seen");
    assert!(!shows(&harness, "musicctl was not updated"));

    let (client, mut harness) = page(update(json!({"mode": "auto", "is_newer": false})));
    let error = json!({"type": "MusicctlError", "message": why, "exit_code": 1});
    let failed = json!({"ok": false, "data": null, "error": error, "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, ("update get".into(), failed));
    answer(&client, CHECK, update(json!({"mode": "auto"})));
    harness.click(Role::Button, "Check for updates");
    until(&mut harness, why);
    harness.settle();
    assert!(!shows(&harness, "The new musicctl was not downloaded"));
}

#[test]
fn the_page_is_good_in_every_look() {
    let (_, mut harness) = page(update(json!({})));
    pictures(&mut harness, "update-page", |_| {});
}

#[test]
fn a_look_by_hand_says_that_it_looks_and_why_it_could_not() {
    let (client, mut harness) = page(update(json!({"is_newer": false})));
    let error = json!({"type": "MusicctlError", "message": "No connection to GitHub.", "exit_code": 1});
    let failed = json!({"ok": false, "data": null, "error": error, "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, (CHECK.into(), failed));
    *client.held.lock().unwrap() = Some(CHECK.into());
    harness.click(Role::Button, "Check for updates");
    until(&mut harness, "Looking for a newer version…");
    assert!(harness.get(Role::Button, "Check for updates").node.is_disabled());
    *client.held.lock().unwrap() = None;
    until(&mut harness, "No connection to GitHub.");
    assert!(shows(&harness, "This is the newest version."), "what was known stays");
    picture(&harness, "update-page-offline");
}

#[test]
fn the_choice_is_saved_and_followed_at_once() {
    let (client, mut harness) = page(update(json!({"checked": ""})));
    let looks = *client.looks.lock().unwrap();
    answer(&client, CHECK, update(json!({"mode": "auto"})));
    harness.click(Role::ComboBox, "When there is a new version");
    harness.settle();
    harness.click(Role::ListBoxOption, "Update by itself");
    draw_until(&mut harness, "another look", |_| *client.looks.lock().unwrap() > looks);
    let calls = until_called(&client, &mut harness, "update get");
    assert!(calls.contains(&format!("config set -- {MODE} \"auto\"")), "{calls:?}");
}

#[test]
fn the_page_shows_what_is_new_in_the_version_that_runs() {
    let mine = json!({"installed": VERSION, "installed_notes": NOTES, "installed_published": "2026-12-25T08:00:00Z"});
    let same = json!({"installed": VERSION, "newest": VERSION, "is_newer": false});
    for found in [mine, same] {
        let (_, mut harness) = page(update(found));
        harness.click(Role::Button, "What is new in this version");
        until(&mut harness, &format!("What is new in musicctl {VERSION}"));
        harness.settle();
        assert!(harness.find(Role::Heading, "Themes").is_some());
        assert!(has(&harness, "Close") && !has(&harness, "Update now") && !shows(&harness, "Updated to"));
    }
}

#[test]
fn the_first_start_names_what_happens_about_updates() {
    let (client, mut harness) = super::setup::start_empty(super::setup::state(3));
    answer(&client, "config options", options(&[(MODE, json!("off"))]));
    harness.app.shared.options.reload();
    harness.app.model.setup.step = crate::screens::setup::LAST;
    harness.app.page = Page::Setup;
    until(&mut harness, "Updates: Only when I look");
    harness.settle();
    picture(&harness, "setup-updates");
    harness.click(Role::Button, "Change what musicctl does about updates");
    draw_until(&mut harness, "the setting", |harness| super::settings::is_open(harness, "Updates"));
}

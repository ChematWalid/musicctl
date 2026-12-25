//! What the GUI asks before it closes: everything that would be lost, once, and nothing else.

use super::changed_meanwhile::run;
use super::player::report;
use super::suggestions::{hold, job};
use super::*;
use crate::state::smart::Rule;

const CLOSE: &str = "Close anyway";
const RUNS: &str = "Still running: Sync everything.";
const LOST: &str = "this is lost: the changes of “Rap”, what is typed in Settings.";

/// Presses the button that closes the window; whether that closed it at once.
fn close(harness: &mut Harness<Gui>) -> bool {
    let closes = harness.app.close_requested(WindowId::MAIN);
    let_pass(harness);
    closes
}

/// Lets a dialog open or close. While a job runs, the spinner never settles.
fn let_pass(harness: &mut Harness<Gui>) {
    harness.frame();
    harness.advance(Duration::from_secs(1));
    harness.frame();
}

fn press(harness: &mut Harness<Gui>, button: &str) {
    harness.click(Role::Button, button);
    let_pass(harness);
}

fn asks(harness: &Harness<Gui>) -> bool {
    harness.find(Role::Button, CLOSE).is_some()
}

/// Whether the click on `button` closes the window.
fn closes_after(harness: &mut Harness<Gui>, button: &str) -> bool {
    let mut closed = harness.click(Role::Button, button).close_window;
    for _ in 0..5 {
        closed |= harness.frame().close_window;
    }
    closed
}

fn type_something(harness: &mut Harness<Gui>) {
    let model = &mut harness.app.model;
    model.smart.write(Rule { name: "Rap".into(), ..Default::default() }, false);
    model.smart.draft.as_mut().unwrap().rule.limit = 7;
    model.settings.drafts.texts.insert("paths.songs".into(), "/new".into());
}

/// Starts a sync that ends with the GUI and does not end by itself.
fn sync(client: &Fake, harness: &mut Harness<Gui>) {
    hold(client);
    *client.is_own.lock().unwrap() = true;
    run(harness, |model, ui| model.shared.run(ui, "Sync everything", crate::args!["sync"]));
    job(harness, |job| job.entry.is_some());
}

#[test]
fn what_is_not_saved_is_named_before_the_gui_closes() {
    let (_, mut harness) = start();
    type_something(&mut harness);
    assert!(!harness.app.close_requested(WindowId::MAIN));
    harness.settle();
    assert!(shows(&harness, LOST), "at once, not when the pointer moves");
    picture(&harness, "closing-unsaved");
    press(&mut harness, "Cancel");
    assert!(harness.app.model.smart.draft.is_some());
    assert!(!close(&mut harness), "it asks again");
    assert!(closes_after(&mut harness, CLOSE));
}

#[test]
fn one_question_names_all_that_is_lost() {
    let (client, mut harness) = start();
    type_something(&mut harness);
    sync(&client, &mut harness);
    assert!(!close(&mut harness));
    assert!(shows(&harness, RUNS) && shows(&harness, LOST));
    picture(&harness, "closing-all");
    assert!(closes_after(&mut harness, CLOSE));
}

#[test]
fn the_wish_to_close_waits_for_the_answer_to_another_question() {
    let (client, mut harness) = start();
    sync(&client, &mut harness);
    run(&mut harness, |model, ui| model.shared.ask(ui, "Delete Mix?", "", "Delete", |_, _| {}));
    let_pass(&mut harness);
    assert!(!close(&mut harness));
    assert!(shows(&harness, "Delete Mix?") && !asks(&harness));
    press(&mut harness, "Cancel");
    assert!(asks(&harness) && shows(&harness, RUNS));
    assert!(!close(&mut harness), "the same question is open");
    press(&mut harness, "Cancel");
    assert!(!asks(&harness), "one answer is enough");
}

#[test]
fn a_cancelled_closing_takes_the_consent_back() {
    let (client, mut harness) = start();
    client.own_player(Some("mpv"));
    report(&client, &mut harness, json!({}));
    sync(&client, &mut harness);
    assert!(!close(&mut harness));
    press(&mut harness, CLOSE);
    assert!(shows(&harness, "Music is playing"));
    press(&mut harness, "Cancel");
    assert!(!close(&mut harness));
    assert!(asks(&harness), "the sync would end without a question");
    press(&mut harness, CLOSE);
    assert!(closes_after(&mut harness, "Stop the music"));
}

#[test]
fn what_the_gui_began_by_itself_does_not_hold_it() {
    let (client, mut harness) = start();
    sync(&client, &mut harness);
    let shared = &mut harness.app.shared;
    let number = shared.jobs.all()[0].number;
    shared.jobs.began_by_itself(number);
    assert!(close(&mut harness));
}

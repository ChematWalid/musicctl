//! The songs of this computer on the phone: the tab in Settings.

use super::features::{answer, until, until_called};
use super::settings::options;
use super::*;

/// The password that the fake server makes.
pub const MADE: &str = "made4-upxxx-pass7-wordx-only2";
const SWITCH: &str = "Play on the phone what is on this computer";

fn status(changes: Value) -> Value {
    let mut all = json!({"on": true, "running": true, "possible": true, "why": "", "ok": true, "reach": "tailscale",
        "addresses": ["http://127.0.0.1:8766"], "user": "musicctl", "has_password": true, "last_seen": null,
        "apps": [{"name": "Tempus", "system": "Android", "page": "https://example.org/tempus", "hint": ""},
                 {"name": "Amperfy", "system": "iPhone", "page": "https://example.org/amperfy", "hint": "Set Raw."}],
        "tried_on_phone": false});
    for (name, value) in changes.as_object().unwrap() {
        all[name] = value.clone();
    }
    all
}

/// The tab, where musicctl says this.
fn tab(changes: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "phone status", status(changes));
    answer(&client, "config options", options(&[]));
    harness.app.shared.options.reload();
    harness.resize(1200, 1400);
    harness.click(Role::Link, "Settings");
    harness.click(Role::Tab, "Phone");
    wait(&mut harness, |gui| gui.model.phone.status.value.is_some() && gui.shared.options.value.is_some());
    calls(&client);
    (client, harness)
}

fn say(client: &Fake, changes: Value) {
    client.answers.lock().unwrap().retain(|(line, _)| line != "phone status");
    answer(client, "phone status", status(changes));
}

fn has(harness: &Harness<Gui>, role: Role, name: &str) -> bool {
    harness.find(role, name).is_some()
}

#[test]
fn the_first_time_it_is_turned_on_the_password_is_shown_once() {
    let (client, mut harness) =
        tab(json!({"on": false, "running": false, "ok": null, "has_password": false}));
    assert!(shows(&harness, "Off: no phone gets anything from here."));
    say(&client, json!({}));
    harness.click(Role::Switch, SWITCH);
    until(&mut harness, MADE);
    harness.settle();
    picture(&harness, "phone-password");
    assert_eq!(calls(&client), ["phone on", "a new password for the phone"]);
    harness.click(Role::Button, "Copy the password");
    harness.settle();
    harness.click(Role::Button, "Done");
    harness.settle();
    harness.frame();
    assert!(!shows(&harness, MADE));
    assert!(harness.app.model.phone.login.is_none(), "it is kept nowhere");
    until(&mut harness, "Ready for the phone.");
    harness.click(Role::Switch, SWITCH);
    assert_eq!(until_called(&client, &mut harness, "phone")[0], "phone off");
}

#[test]
fn a_new_password_is_made_only_after_a_question() {
    let (client, mut harness) = tab(json!({}));
    harness.click(Role::Button, "New password");
    until(&mut harness, "Make a new password?");
    harness.settle();
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert!(calls(&client).is_empty());
    harness.click(Role::Button, "New password");
    until(&mut harness, "every app has to get the new one");
    harness.settle();
    let buttons = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some("New password"));
    let confirm = buttons.max_by(|a, b| a.rect().x.total_cmp(&b.rect().x)).unwrap();
    let confirm =
        if harness.all(Role::Button).iter().filter(|it| it.name() == Some("New password")).count() > 1 {
            confirm.center()
        } else {
            harness.get(Role::Button, "New password").center()
        };
    harness.click_at(confirm);
    until(&mut harness, MADE);
}

#[test]
fn tailscale_has_steps_and_no_address_that_would_not_work() {
    let (_, harness) = tab(json!({}));
    picture(&harness, "phone");
    assert!(has(&harness, Role::Button, "Copy tailscale serve --bg 8766"));
    assert!(!shows(&harness, "127.0.0.1"), "nobody can type that into a phone");
    assert!(shows(&harness, "not with a real phone yet") && shows(&harness, "No app was here yet."));
    assert!(shows(&harness, "This computer has to be on and awake."));
}

#[test]
fn at_home_every_address_can_be_copied_and_the_app_that_was_here_is_named() {
    let seen = json!({"at": "2026-01-02T03:04:05+00:00", "app": "Tempus"});
    let addresses = json!(["http://192.168.1.5:8766", "http://10.0.0.7:8766"]);
    let (_, mut harness) =
        tab(json!({"reach": "home", "addresses": addresses, "last_seen": seen, "tried_on_phone": true}));
    assert!(has(&harness, Role::Button, "Copy http://192.168.1.5:8766"));
    harness.click(Role::Button, "Copy http://10.0.0.7:8766");
    until(&mut harness, "Copied");
    assert!(!shows(&harness, "Tailscale gives") && !shows(&harness, "real phone"));
    assert!(shows(&harness, "Tempus was here last"));
    let (_, harness) = tab(json!({"reach": "home", "addresses": []}));
    assert!(shows(&harness, "This computer is in no network now."));
}

#[test]
fn the_network_at_home_is_chosen_only_after_its_danger_was_read() {
    let (client, mut harness) = tab(json!({}));
    harness.click(Role::ComboBox, "How the phone gets here");
    harness.settle();
    harness.click(Role::ListBoxOption, "In the network at home");
    until(&mut harness, "somebody can overhear the login");
    harness.settle();
    assert!(calls(&client).is_empty());
    harness.click(Role::Button, "Save");
    let lines = until_called(&client, &mut harness, "config set");
    assert!(lines.contains(&r#"config set -- phone.reach "home""#.to_owned()), "{lines:?}");
    harness.click(Role::Tab, "Options");
    harness.settle();
    assert!(!has(&harness, Role::ComboBox, "How the phone gets here"), "it is in one place");
}

#[test]
fn where_the_system_cannot_run_it_only_the_reason_is_there() {
    let why = "This needs systemd, which does not run here.";
    let (_, harness) = tab(json!({"on": false, "running": false, "possible": false, "why": why, "ok": null}));
    assert!(shows(&harness, why));
    assert!(!has(&harness, Role::Switch, SWITCH) && !has(&harness, Role::Button, "New password"));
}

#[test]
fn one_that_stopped_can_be_started_again() {
    let (client, mut harness) = tab(json!({"running": false, "ok": false}));
    assert!(shows(&harness, "On, but it does not run."));
    harness.click(Role::Button, "Start it again");
    assert_eq!(until_called(&client, &mut harness, "phone")[0], "phone on");
}

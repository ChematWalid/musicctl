//! Where no systemd runs, as in a container, nothing offers what only it could do.

use super::daily::{days, discover};
use super::features::{answer, until, until_called};
use super::home::home;
use super::settings::{open_group, options};
use super::setup::state;
use super::year::year_with;
use super::*;
use crate::state::problem::{Action, Problem};

const WHY: &str = "Counting plays in the background needs systemd, which does not run here.";
const COUNT: &str = "Count what I listen to";

/// What musicctl answers there: the row, and an error for people in a terminal.
fn leave_out_timers(client: &Fake, harness: &mut Harness<Gui>) {
    let message = "This needs systemd, which does not run here. `musicctl watch` counts as long as it runs.";
    let envelope = json!({"ok": false, "data": {"name": "daily", "enabled": false, "possible": false},
        "error": {"type": "NoTimersError", "message": message, "exit_code": 1, "action": ""},
        "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, ("timer".into(), envelope));
    harness.app.daily.reload();
    harness.app.counting.service.reload();
    wait(harness, |gui| gui.shared.without_timers);
    harness.settle();
    harness.frame();
}

/// It says why, without a button, a switch or the words for a terminal.
fn only_says_why(harness: &Harness<Gui>) {
    assert!(shows(harness, WHY));
    assert!(harness.find(Role::Button, COUNT).is_none() && harness.find(Role::Switch, COUNT).is_none());
    assert!(!shows(harness, "musicctl watch") && !shows(harness, "This needs systemd"));
}

#[test]
fn home_without_plays_says_why() {
    let (client, mut harness) = home(&json!({"greeting": "Hi", "songs": 5, "plays": 0, "sections": []}));
    assert!(harness.find(Role::Button, COUNT).is_some(), "an older musicctl does not say what is possible");
    leave_out_timers(&client, &mut harness);
    only_says_why(&harness);
}

#[test]
fn a_year_without_plays_says_why() {
    let nothing = json!({"year": 2026, "years": [], "note": "", "chapters": [], "action": "count_plays"});
    let (client, mut harness) = year_with(Setup::new(), nothing);
    leave_out_timers(&client, &mut harness);
    only_says_why(&harness);
}

#[test]
fn sending_plays_as_you_listen_says_why() {
    let (client, mut harness) = start();
    leave_out_timers(&client, &mut harness);
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Tab, "Listening history");
    until(&mut harness, "Send plays as you listen");
    only_says_why(&harness);
}

#[test]
fn the_guide_says_why_and_keeps_its_other_choices() {
    let (client, mut harness) = start();
    answer(&client, "setup", state(5));
    leave_out_timers(&client, &mut harness);
    harness.app.page = Page::Setup;
    harness.app.model.setup.step = crate::screens::setup::TASTE + 1;
    until(&mut harness, "All of this is off until you turn it on.");
    harness.settle();
    only_says_why(&harness);
    assert!(harness.find(Role::Switch, "Do count_plays?").is_none());
    assert!(harness.find(Role::Switch, "Do daily?").is_some());
}

#[test]
fn a_message_has_no_button_for_it() {
    let (client, mut harness) = start();
    leave_out_timers(&client, &mut harness);
    harness.app.shared.error =
        Some(Problem { text: "No plays yet.".into(), action: Action::CountPlays, ..Problem::default() });
    until(&mut harness, "No plays yet.");
    harness.settle();
    assert!(harness.find(Role::Button, COUNT).is_none());
}

#[test]
fn the_offer_of_a_playlist_each_day_is_for_the_open_gui() {
    let (client, mut harness) = discover(days(json!([]), "ask", Value::Null));
    assert!(shows(&harness, "also while the GUI is closed"));
    leave_out_timers(&client, &mut harness);
    assert!(shows(&harness, "Downloads about 20 songs each day, while the GUI is open"));
    assert!(harness.find(Role::Button, "Turn on a new playlist each day").is_some());
}

/// The setting is enough for the GUI, which makes the playlist when it is open.
#[test]
fn settings_leave_the_playlist_of_each_day_to_the_gui() {
    let (client, mut harness) = start();
    leave_out_timers(&client, &mut harness);
    answer(&client, "config options", options(&[]));
    harness.app.shared.options.reload();
    harness.resize(1200, 4000);
    harness.click(Role::Link, "Settings");
    open_group(&mut harness, "Recommendations");
    until(&mut harness, "based on what you play and like, while the GUI is open.");
    harness.settle();
    assert!(!shows(&harness, "Time of day"));
    calls(&client);
    harness.click(Role::Switch, "Make a new playlist each day");
    let lines = until_called(&client, &mut harness, "config set");
    draw_until(&mut harness, "the end of the change", |harness| !harness.app.daily.switching);
    assert_eq!(lines, ["config set -- recommend.daily \"auto\""]);
    assert!(harness.app.shared.error.is_none());
    open_group(&mut harness, "Playback");
    until(&mut harness, WHY);
    only_says_why(&harness);
}

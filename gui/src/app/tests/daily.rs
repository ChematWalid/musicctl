//! The recommendation playlist of each day, through the window.

use cpui::Date;

use super::features::{answer, until, until_called};
use super::*;

fn day(name: &str, made_on: &str, today: bool) -> Value {
    json!({"name": format!("{name} Recommendation"), "weekday": name, "made_on": made_on, "seeds": ["A - One"],
           "reason": "Based on One, which you play most", "tracks": 20, "today": today})
}

/// A run of `recommend --daily` today.
fn run(state: &str) -> Value {
    json!({"id": "1", "at": format!("{}T00:05:00+00:00", Date::today()), "origin": "timer",
           "command": "recommend --daily --if-due", "title": "Make the daily recommendations",
           "state": state, "error": "YouTube does not answer."})
}

fn days(days: Value, mode: &str, last_run: Value) -> Value {
    let list = days.as_array().unwrap();
    let due = !list.iter().any(|day| day["today"] == true);
    json!({"due": due, "mode": mode, "size": 20, "days": days, "last_run": last_run})
}

/// The Discover page when `recommend days` says `known`.
fn discover(known: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    say(&client, &mut harness, known);
    harness.click(Role::Link, "Discover");
    harness.frame();
    (client, harness)
}

fn say(client: &Fake, harness: &mut Harness<Gui>, known: Value) {
    answer(client, "recommend days", known);
    harness.app.daily.reload();
    // Not `wait`: a spinner never settles.
    for _ in 0..500 {
        harness.frame();
        if !harness.app.daily.days.loading && !harness.app.daily.days.is_new() {
            return;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    panic!("never read");
}

fn old() -> Value {
    json!([day("Monday", "2026-12-07", false)])
}

/// Whether the button is filled: its inside has another colour than what is beside it.
pub fn filled(harness: &Harness<Gui>, name: &str) -> bool {
    let (area, picture) = (harness.get(Role::Button, name).rect(), harness.snapshot());
    let row = (area.y + area.h / 2.0) as usize * picture.width as usize;
    picture.pixels[row + area.x as usize + 5] != picture.pixels[row + area.x as usize - 4]
}

#[test]
fn one_button_stands_out() {
    let (client, mut harness) = discover(days(old(), "ask", Value::Null));
    let song = json!({"artist": "New", "title": "First", "url": "https://youtu.be/aaaaaaaaaaa"});
    answer(&client, "recommend last", json!({"recommendations": [song]}));
    harness.app.suggestions.reload();
    until(&mut harness, "Add all to…");
    harness.settle();
    let shown = |harness: &Harness<Gui>, card: &str| {
        [card, "Find more", "Add all to…"].map(|name| filled(harness, name))
    };
    assert_eq!(shown(&harness, "Make today's playlist"), [true, false, false]);

    say(&client, &mut harness, days(json!([day("Tuesday", "2026-12-08", true)]), "ask", Value::Null));
    harness.settle();
    let play = "Play Today's playlist · 20 songs";
    assert_eq!(shown(&harness, play), [false, true, false], "nothing to do about today's");
}

#[test]
fn nothing_is_downloaded_before_somebody_turns_it_on() {
    let (client, mut harness) = discover(days(json!([]), "ask", Value::Null));
    assert!(shows(&harness, "A new playlist each day?"));
    assert!(shows(&harness, "Downloads about 20 songs each day"), "it says how much before the first time");
    assert!(calls(&client).is_empty());

    answer(&client, "recommend days", days(json!([]), "auto", Value::Null));
    harness.click(Role::Button, "Turn on a new playlist each day");
    let lines = until_called(&client, &mut harness, "recommend --daily");
    let expected =
        ["config set -- recommend.daily \"auto\"", "timer enable daily", "recommend --daily --if-due"];
    assert_eq!(lines, expected, "the first one is made at once, and only once");
}

#[test]
fn a_missing_one_is_made_after_a_click() {
    let (client, mut harness) = discover(days(old(), "ask", Value::Null));
    assert!(shows(&harness, "It downloads about 20 songs"));
    assert!(calls(&client).is_empty());
    answer(&client, "recommend days", days(json!([day("Tuesday", "2026-12-08", true)]), "ask", Value::Null));
    harness.click(Role::Button, "Make today's playlist");
    let lines = until_called(&client, &mut harness, "recommend --daily");
    assert_eq!(lines, ["recommend --daily --if-due"]);
    until(&mut harness, "Today's playlist · 20 songs");
}

#[test]
fn it_says_how_far_it_is() {
    let (client, mut harness) = discover(days(old(), "ask", Value::Null));
    client.ended.lock().unwrap().push((json!(0), json!({"ok": true, "meta": {"warnings": []}})));
    harness.click(Role::Button, "Make today's playlist");
    until(&mut harness, "Making today's playlist");
    std::thread::sleep(Duration::from_millis(100)); // the number of the job
    client.say(json!({"type": "progress", "job": 1, "done": 12.0, "total": 20.0, "message": ""}));
    until(&mut harness, "12 of 20");
}

#[test]
fn one_that_a_timer_makes_is_not_made_twice() {
    let (client, harness) = discover(days(old(), "auto", run("running")));
    assert!(shows(&harness, "Making today's playlist"));
    assert!(calls(&client).is_empty());
}

#[test]
fn a_failure_says_why_and_can_be_repeated() {
    let (client, mut harness) = discover(days(old(), "auto", run("failed")));
    assert!(
        shows(&harness, "Today's playlist could not be made") && shows(&harness, "YouTube does not answer.")
    );
    assert!(calls(&client).is_empty(), "not again by itself");
    harness.click(Role::Button, "Try again to make today's playlist");
    until_called(&client, &mut harness, "recommend --daily --if-due");
}

#[test]
fn todays_plays_and_older_ones_have_a_date() {
    let list = json!([day("Tuesday", "2026-12-08", true), day("Monday", "2026-12-07", false)]);
    let (client, mut harness) = discover(days(list, "ask", Value::Null));
    assert!(shows(&harness, "Based on One, which you play most"));
    harness.click(Role::Button, "Play Today's playlist · 20 songs");
    let lines = until_called(&client, &mut harness, "play");
    assert_eq!(lines[0], "play --background -- Tuesday Recommendation");

    harness.click(Role::Tab, "Each day");
    until(&mut harness, "Monday 7 December");
    assert!(!shows(&harness, "Tuesday 8 December"), "today's is there once");
    harness.click(Role::Button, "Open Monday 7 December");
    wait(&mut harness, |gui| gui.page == Page::Tracks);
}

#[test]
fn it_is_turned_on_and_off_in_the_settings() {
    let (client, mut harness) = start();
    harness.resize(1200, 1600); // all options at once
    let timer = json!({"name": "daily", "enabled": true, "own": false, "at": "07:30"});
    answer(&client, "timer status", timer);
    say(&client, &mut harness, days(old(), "ask", Value::Null));
    harness.click(Role::Link, "Settings");
    until(&mut harness, "New recommendations each day");
    harness.settle();
    harness.click(Role::Switch, "Make a new playlist each day");
    let lines = until_called(&client, &mut harness, "timer disable");
    assert_eq!(lines[1..3], ["config set -- recommend.daily \"off\"", "timer disable daily"], "{lines:?}");
}

#[test]
fn a_timer_that_the_user_wrote_keeps_its_time() {
    let (client, mut harness) = start();
    answer(&client, "timer status", json!({"name": "daily", "enabled": true, "own": true}));
    say(&client, &mut harness, days(old(), "ask", Value::Null));
    harness.click(Role::Link, "Settings");
    until(&mut harness, "You wrote the timer for this yourself");
}

#[test]
fn the_clock_is_that_of_the_system() {
    // Of en_US, ar_SA, de_DE and C, and when it is not known.
    let formats = ["%r", "%Z %I:%M:%S ", "%T", "%H:%M:%S", ""];
    assert_eq!(formats.map(counts_to_twelve), [true, true, false, false, false]);
}

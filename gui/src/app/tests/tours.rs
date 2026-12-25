//! What the tours of `click-through` and `packaging/windows` look for in the settings is there under that name.
//!
//! The tours open the real GUI, so they run only on GitHub.

use super::features::answer;
use super::settings::options;
use super::*;
use crate::state::news::VERSION;

/// The version that the tours of an update make and find.
const NEXT: &str = "99.0.0";
const GROUPS: &str = include_str!("../../../click-through/settings.json");
const NEW_USER: &str = include_str!("../../../click-through/new_user.json");
const UPDATE: &str = include_str!("../../../click-through/update.json");
const LOG_IN: &str = "Log in to YouTube Music";
/// The smallest screen that a tour has, and that on Linux.
const SCREENS: [(u32, u32); 2] = [(1024, 700), (1280, 900)];

fn role(name: &str) -> Role {
    match name {
        "link" => Role::Link,
        "page tab" => Role::Tab,
        "button" => Role::Button,
        _ => panic!("a tour looks for a {name}"),
    }
}

/// Whether something is called this, of any kind that a tour finds without one.
fn is_there(harness: &Harness<Gui>, name: &str) -> bool {
    let kinds = [Role::Heading, Role::TextInput, Role::ComboBox, Role::Switch, Role::Button];
    shows(harness, name) || kinds.into_iter().any(|kind| harness.find(kind, name).is_some())
}

fn opened(size: (u32, u32)) -> Harness<Gui> {
    let (client, mut harness) = start();
    answer(&client, "config options", options(&[]));
    let account = json!({"service": "ytmusic", "state": "disconnected", "account": null, "detail": null});
    answer(&client, "auth status", json!([account]));
    harness.resize(size.0, size.1);
    harness
}

#[test]
fn the_tours_find_every_group_of_the_settings_and_what_is_only_there() {
    let tour: serde_json::Map<String, Value> = serde_json::from_str(GROUPS).unwrap();
    let known = options(&[]);
    let known = known["groups"].as_array().unwrap().iter().map(|group| group["name"].as_str().unwrap());
    assert!(known.eq(tour.keys()), "a tour goes to each group");
    for size in SCREENS {
        let mut harness = opened(size);
        harness.click(Role::Link, "Settings");
        draw_until(&mut harness, "the settings", |harness| is_there(harness, "Find a setting"));
        for (group, there) in &tour {
            let there = there.as_str().unwrap();
            assert!(group == "Appearance" || !is_there(&harness, there), "{there} is not only in {group}");
            harness.click(Role::Link, &format!("{group} settings"));
            draw_until(&mut harness, there, |harness| is_there(harness, there));
            harness.settle();
        }
    }
}

/// Up to the login, which needs a program that is missing.
#[test]
fn a_new_user_finds_in_the_settings_what_the_tours_look_for() {
    let parts: Vec<Value> = serde_json::from_str(NEW_USER).unwrap();
    let steps = |part: &Value| -> Vec<Vec<String>> { serde_json::from_value(part["steps"].clone()).unwrap() };
    let mut visits = 0;
    for steps in parts.iter().map(steps) {
        let Some(begin) = steps.iter().position(|step| step[1] == "Settings") else { continue };
        visits += 1;
        let mut harness = opened(SCREENS[0]);
        for step in &steps[begin..] {
            let name = &step[1];
            if step[0] == "shows" || name == LOG_IN {
                draw_until(&mut harness, name, |harness| is_there(harness, name));
                let button = harness.find(Role::Button, name);
                assert!(button.is_none_or(|it| it.rect().bottom() < SCREENS[0].1 as f32), "{name} is seen");
            }
            if name == LOG_IN {
                break;
            }
            if step[0] == "click" {
                harness.click(role(&step[2]), name);
                harness.settle();
            }
        }
    }
    assert_eq!(visits, 2);
}

#[test]
fn the_tours_of_windows_know_the_settings_by_the_field_that_is_always_there() {
    for tour in [
        include_str!("../../../click-through/run.ps1"),
        include_str!("../../../../packaging/windows/try.ps1"),
    ] {
        assert!(tour.contains("\"Find a setting\""));
    }
    let new_user = include_str!("../../../click-through/new-user.ps1");
    assert!(new_user.contains("\"Accounts settings\" \"link\"") && new_user.contains(LOG_IN));
}

fn update(changes: &Value) -> Value {
    let mut all = json!({"installed": VERSION, "newest": NEXT, "is_newer": true, "possible": true, "looked": true,
        "notes": "New.", "published": "2027-01-10T08:00:00Z", "size": 1000, "checked": "2027-01-10T09:00:00+00:00"});
    all.as_object_mut().unwrap().extend(changes.as_object().unwrap().clone());
    all
}

/// Whether the name of something begins as `wanted` says, which is how the tours of Windows look.
fn is_named(harness: &Harness<Gui>, wanted: &str) -> bool {
    let begin = wanted.trim_end_matches('*');
    let kinds = [Role::Label, Role::Alert, Role::Status, Role::Button, Role::Heading, Role::Link];
    let mut all = kinds.into_iter().flat_map(|kind| harness.all(kind));
    all.any(|it| it.name().is_some_and(|name| name.starts_with(begin)))
}

/// Does the steps of `part`, as the tours do them.
fn go(harness: &mut Harness<Gui>, part: &str) {
    go_as(harness, part, NEXT);
}

/// The same with `version` as the one that the tours make.
fn go_as(harness: &mut Harness<Gui>, part: &str, version: &str) {
    let tour = UPDATE.replace(NEXT, version);
    let mut tour: serde_json::Map<String, Value> = serde_json::from_str(&tour).unwrap();
    let steps: Vec<Vec<String>> = serde_json::from_value(tour.remove(part).unwrap()).unwrap();
    for step in steps {
        let name = &step[1];
        match step[0].as_str() {
            "click" => {
                let kind = step.get(2).map_or(Role::Button, |kind| role(kind));
                draw_until(harness, name, |harness| harness.find(kind, name).is_some());
                harness.settle();
                harness.click(kind, name);
            }
            "shows" => draw_until(harness, name, |harness| is_named(harness, name)),
            "key" => {
                assert_eq!(name, "enter");
                harness.settle();
                harness.key(cpui::Key::Enter);
                harness.settle();
            }
            what => assert_eq!(what, "picture"),
        }
    }
}

#[test]
fn the_tour_of_an_update_finds_its_way_past_a_broken_file() {
    for size in SCREENS {
        let (client, mut harness) = start();
        answer(&client, "config options", options(&[]));
        answer(&client, "update check", update(&json!({})));
        harness.resize(size.0, size.1);
        let why = format!("musicctl-{NEXT}-py3-none-any.whl is damaged, or not the file that was released.");
        let error = json!({"type": "MusicctlError", "message": &why, "exit_code": 1});
        let broken = json!({"ok": false, "data": null, "error": error, "meta": {"warnings": []}});
        client.answers.lock().unwrap().insert(0, ("update get".into(), broken));
        go(&mut harness, "broken");
        assert!(shows(&harness, &why), "the picture of the tour has the reason");
        answer(&client, "update get", update(&json!({"ready": true})));
        go(&mut harness, "update");
        super::features::until_called(&client, &mut harness, "apart: update install");
    }
}

#[test]
fn the_tour_of_an_update_goes_on_after_one_that_failed() {
    let (client, mut harness) = start();
    answer(&client, "update check", update(&json!({"failed": "The setup ended with 5.", "ready": true})));
    harness.advance(Duration::from_secs(6));
    go(&mut harness, "failed");
    go(&mut harness, "update");
    super::features::until_called(&client, &mut harness, "apart: update install");
}

#[test]
fn the_tour_of_an_update_reads_what_is_new_and_closes_it() {
    let before = json!({"page": "stats", "version": "0.0.9"});
    let now = update(&json!({"newest": VERSION, "is_newer": false}));
    let (path, _, mut harness) = super::updated::first_start("tour", &before, now, Value::Null);
    go_as(&mut harness, "updated", VERSION);
    assert!(!is_named(&harness, "What is new in musicctl"));
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}

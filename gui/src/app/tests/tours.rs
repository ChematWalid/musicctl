//! What the tours of `click-through` and `packaging/windows` look for in the settings is there under that name.
//!
//! The tours open the real GUI, so they run only on GitHub.

use super::features::answer;
use super::settings::options;
use super::*;

const GROUPS: &str = include_str!("../../../click-through/settings.json");
const NEW_USER: &str = include_str!("../../../click-through/new_user.json");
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

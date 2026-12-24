//! A message about a setting opens it, and one about a file has its folder.

use super::features::{answer, until};
use super::settings::options;
use super::*;
use crate::state::problem::{Action, Problem};
use crate::state::remedy::way_out;

const WRONG: &str = "It cannot be so.";

fn refuse(client: &Fake, line: &str, error: Value) {
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []}, "error": error});
    client.answers.lock().unwrap().insert(0, (line.into(), refused));
}

fn about(setting: &str) -> Value {
    json!({"type": "SettingError", "message": WRONG, "exit_code": 2, "action": "edit_settings", "setting": setting})
}

/// The settings, after the button of a message about `setting` was used.
fn led_to(setting: &str) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "config options", options(&[]));
    harness.app.shared.options.reload();
    refuse(&client, "phone status", about("phone.port"));
    refuse(&client, "rename", about(setting));
    harness.click(Role::Link, "Settings");
    wait(&mut harness, |gui| gui.shared.options.value.is_some());
    harness.click(Role::Link, "Library");
    harness.app.shared.send(Box::new(|model, ui| model.shared.act(ui, vec!["rename".into()], "Renamed")));
    until(&mut harness, WRONG);
    harness.settle();
    harness.frame();
    harness.click(Role::Button, "Open Settings");
    draw_until(&mut harness, "the settings", |harness| harness.app.page == Page::Settings);
    until(&mut harness, WRONG);
    harness.settle();
    (client, harness)
}

fn selected(harness: &Harness<Gui>, tab: &str) -> bool {
    harness.get(Role::Tab, tab).node.is_selected() == Some(true)
}

#[test]
fn a_wrong_setting_is_opened_with_the_reason_beside_it() {
    for (setting, tab) in
        [("recommend.daily_keep", "Options"), ("watch.players", "Advanced"), ("phone.port", "Phone")]
    {
        let (_, harness) = led_to(setting);
        picture(&harness, &format!("wrong-{tab}"));
        assert!(selected(&harness, tab), "{setting}");
        let reasons: Vec<_> = harness.all(Role::Alert).iter().map(|it| it.rect().y).collect();
        assert!(
            matches!(reasons[..], [y] if (0.0..660.0).contains(&y)),
            "{setting}: once, in sight: {reasons:?}"
        );
        assert!(harness.find(Role::Button, "Open Settings").is_none(), "{setting}: it is open");
    }
}

#[test]
fn a_message_that_names_no_setting_stays_at_the_top() {
    let (_, harness) = led_to("");
    assert!(selected(&harness, "Options") && shows(&harness, WRONG));
}

#[test]
fn the_reason_goes_when_the_settings_change() {
    let (_, mut harness) = led_to("recommend.daily_keep");
    harness.app.model.config_changed();
    draw_until(&mut harness, "no reason", |harness| !shows(harness, WRONG));
}

#[test]
fn a_file_leads_to_its_folder_but_a_full_disk_to_what_takes_the_space() {
    let (client, mut harness) = start();
    let error = json!({"type": "UnusableFileError", "message": WRONG, "exit_code": 1, "action": "",
                       "folder": "/music/Tracks"});
    refuse(&client, "rename", error);
    harness.app.shared.send(Box::new(|model, ui| model.shared.act(ui, vec!["rename".into()], "Renamed")));
    until(&mut harness, "Open the folder");
    assert_eq!(Problem::remembered().folder, "/music/Tracks");
    let full = Problem { folder: "/music".into(), action: Action::FullDisk, ..Problem::default() };
    assert_eq!(way_out(&full).unwrap().0, "Show what takes the space");
}

#[test]
fn what_the_player_lacks_has_its_button() {
    let (client, mut harness) = start();
    let error = json!({"type": "ProgramMissingError", "message": WRONG, "exit_code": 1, "action": "install_programs"});
    refuse(&client, "player", error);
    let action = vec!["next".to_owned()];
    harness.app.shared.send(Box::new(move |model, ui| model.shared.control(ui, action)));
    until(&mut harness, "Show the programs");
}

//! A message about a setting opens it, and one about a file has its folder.

use super::features::{answer, until};
use super::settings::options;
use super::*;
use crate::state::problem::{Action, Lead, Problem};
use crate::state::remedy::own_way;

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
    assert_eq!(Lead::Error.problem().folder, "/music/Tracks");
    let full = Problem { folder: "/music".into(), action: Action::FullDisk, ..Problem::default() };
    assert_eq!(own_way(&full), None, "its action has the button");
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

const OF_THE_PLAYER: &str = "The port is taken.";

fn wrong(text: &str, setting: &str) -> Problem {
    Problem { text: text.into(), action: Action::EditSettings, setting: setting.into(), ..Problem::default() }
}

/// Two messages, the one of the player last.
fn with_two_messages(of_the_player: Problem) -> Harness<Gui> {
    let (client, mut harness) = start();
    answer(&client, "config options", options(&[]));
    refuse(&client, "phone status", about("phone.port"));
    harness.app.shared.options.reload();
    harness.click(Role::Link, "Settings");
    wait(&mut harness, |gui| gui.shared.options.value.is_some());
    harness.click(Role::Link, "Library");
    harness.settle();
    harness.app.shared.error = Some(wrong(WRONG, "recommend.daily_keep"));
    until(&mut harness, WRONG);
    harness.app.shared.send(Box::new(|model, ui| model.shared.player_failed(ui, of_the_player)));
    until(&mut harness, OF_THE_PLAYER);
    harness.settle();
    spread_out(&mut harness);
    harness
}

/// The last message covers those before it until the mouse is over it.
fn spread_out(harness: &mut Harness<Gui>) {
    harness.move_to((1000.0, 635.0));
    harness.settle();
}

/// Presses the button that is nearest to `text`. The toast for screen readers is beside the window.
fn press_beside(harness: &mut Harness<Gui>, text: &str) {
    let texts = [Role::Label, Role::Alert, Role::Status].into_iter().flat_map(|role| harness.all(role));
    let is_it = |it: &str| it.contains(text);
    let y = texts
        .filter(|it| it.node.live().is_none())
        .filter(|it| [it.name(), it.node.value()].into_iter().flatten().any(is_it))
        .map(|it| it.center().1)
        .last()
        .unwrap();
    let buttons = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some("Open Settings"));
    let near = buttons.map(|it| it.center()).min_by(|a, b| (a.1 - y).abs().total_cmp(&(b.1 - y).abs()));
    harness.click_at(near.unwrap());
    harness.settle();
}

#[test]
fn each_message_leads_to_its_own_setting() {
    for (text, tab) in [(WRONG, "Options"), (OF_THE_PLAYER, "Phone")] {
        let mut harness = with_two_messages(wrong(OF_THE_PLAYER, "phone.port"));
        picture(&harness, "two-messages");
        press_beside(&mut harness, text);
        draw_until(&mut harness, "the settings", |harness| harness.app.page == Page::Settings);
        assert!(selected(&harness, tab), "{text}");
    }
}

#[test]
fn a_message_without_a_button_changes_nothing_for_the_one_before() {
    let mut harness = with_two_messages(OF_THE_PLAYER.to_owned().into());
    harness.click(Role::Button, "Open Settings");
    harness.settle();
    assert!(harness.app.page == Page::Settings && selected(&harness, "Options"));
    assert_eq!(harness.app.model.settings.drafts.wrong.as_ref().unwrap().why.text, WRONG);
}

#[test]
fn a_button_that_stays_leads_there_twice() {
    let (client, mut harness) = start();
    answer(&client, "config options", options(&[]));
    refuse(&client, "list", about("watch.players"));
    harness.app.shared.options.reload();
    harness.app.page = Page::Playlists;
    harness.app.model.library_changed();
    for _ in 0..2 {
        harness.app.page = Page::Playlists;
        until(&mut harness, WRONG);
        harness.settle();
        harness.click(Role::Button, "Open Settings");
        draw_until(&mut harness, "the settings", |harness| harness.app.page == Page::Settings);
        assert_eq!(harness.app.model.settings.drafts.wrong.as_ref().unwrap().why.setting, "watch.players");
    }
}

//! What helps, as a button beside a message.

use super::features::{answer, until, until_called};
use super::gallery::look_in_sizes;
use super::settings::is_open;
use super::*;
use crate::state::problem::{Action, Problem};
use crate::state::remedy::remedy;

/// The app after the button for `action` in the message of an error was used.
fn used(action: Action) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "auth status", json!([]));
    answer(&client, "doctor", json!({"findings": []}));
    calls(&client);
    harness.app.shared.error = Some(Problem { text: "It is not so.".into(), action, ..Problem::default() });
    until(&mut harness, "It is not so.");
    harness.settle();
    harness.frame();
    harness.click(Role::Button, remedy(action).unwrap().0);
    harness.settle();
    (client, harness)
}

#[test]
fn an_action_leads_to_its_page() {
    for (action, page) in [
        (Action::EditSettings, Page::Settings),
        (Action::CreateConfig, Page::Settings),
        (Action::SmartStarters, Page::Smart),
        (Action::InstallPrograms, Page::Programs),
        (Action::UpdatePrograms, Page::Programs),
        (Action::AddSong, Page::Discover),
        (Action::FindDuplicates, Page::Upkeep),
        (Action::ShowActivity, Page::Activity),
    ] {
        let (_, mut harness) = used(action);
        draw_until(&mut harness, "the page", |harness| harness.app.page == page);
    }
    for (action, name) in [
        (Action::SetSecret, "Accounts"),
        (Action::LoginLastfm, "Accounts"),
        (Action::ShowLibrary, "Library"),
        (Action::AddSongs, "Library"),
        (Action::ChooseTaste, "Recommendations"),
    ] {
        assert!(is_open(&used(action).1, name), "{action:?}");
    }
}

#[test]
fn an_action_that_is_a_command_runs_it() {
    for (action, line) in [
        (Action::CountPlays, "timer enable watch"),
        (Action::RefreshPlayers, "players sync"),
        (Action::RestoreConfig, "config restore"),
        (Action::PruneOrphans, "--dry-run sync --prune-orphans"),
        (Action::FindDuplicates, "duplicates"),
    ] {
        let (client, mut harness) = used(action);
        assert_eq!(until_called(&client, &mut harness, line)[0], line);
    }
}

#[test]
fn a_problem_of_the_library_has_its_button() {
    let (client, mut harness) = start();
    let finding = |message: &str, action: &str| json!({"severity": "error", "message": message, "fixable": false, "song": null, "action": action});
    let findings =
        [finding("mpv is missing", "install_programs"), finding("Odd", ""), finding("New", "dance")];
    answer(&client, "doctor", json!({"findings": findings}));
    open_tool(&mut harness, "Maintenance");
    harness.click(Role::Tab, "Problems");
    harness.settle();
    harness.click(Role::Button, "Check");
    until(&mut harness, "mpv is missing");
    harness.settle();
    harness.click(Role::Button, "Show the programs");
    draw_until(&mut harness, "the programs", |harness| harness.app.page == Page::Programs);
    harness.settle();
    harness.click(Role::Button, "Back");
    harness.settle();
    assert_eq!(harness.app.page, Page::Upkeep);
    assert!(shows(&harness, "mpv is missing"), "the same tab");
}

#[test]
fn findings_lead_to_the_search_for_duplicates_and_to_what_runs() {
    let (client, mut harness) = start();
    let finding = json!({"severity": "warning", "message": "probable duplicates: A | B", "fixable": false,
        "song": null, "action": "find_duplicates"});
    let busy = json!({"severity": "warning", "message": "the library is busy: tarab sync", "fixable": false,
        "song": null, "action": "show_activity"});
    answer(&client, "doctor", json!({"findings": [finding, busy]}));
    answer(&client, "duplicates", json!({"groups": [], "merged": {}, "trash": "", "failed": []}));
    open_tool(&mut harness, "Maintenance");
    harness.click(Role::Tab, "Problems");
    harness.settle();
    harness.click(Role::Button, "Check");
    until(&mut harness, "probable duplicates: A | B");
    harness.settle();
    look_in_sizes(&mut harness, "problems");
    calls(&client);
    harness.click(Role::Button, "Look for duplicates");
    assert_eq!(until_called(&client, &mut harness, "duplicates"), ["duplicates"]);
    until(&mut harness, "Finds files with the same recording.");
    look_in_sizes(&mut harness, "duplicates");
    harness.click(Role::Tab, "Problems");
    harness.settle();
    harness.click(Role::Button, "Show what runs");
    draw_until(&mut harness, "the activity", |harness| harness.app.page == Page::Activity);
    look_in_sizes(&mut harness, "activity");
}

#[test]
fn a_list_that_cannot_be_read_has_its_button() {
    let (client, mut harness) = start();
    let envelope = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "TarabError", "message": "The disk is gone.", "exit_code": 1,
                  "action": "show_library"}});
    client.answers.lock().unwrap().insert(0, ("list --where".into(), envelope));
    harness.app.browse.source = Source::Library;
    harness.app.shared.stale = true;
    until(&mut harness, "The disk is gone.");
    harness.settle();
    harness.click(Role::Button, "Show the folders");
    draw_until(&mut harness, "the folders", |harness| is_open(harness, "Library"));
}

#[test]
fn a_warning_of_a_change_has_its_button() {
    let (client, mut harness) = start();
    let envelope = json!({"ok": true, "data": {},
        "meta": {"warnings": ["The device was not there."], "actions": ["", "refresh_players"]}});
    client.answers.lock().unwrap().insert(0, ("rename".into(), envelope));
    harness.app.shared.send(Box::new(|model, ui| model.shared.act(ui, vec!["rename".into()], "Renamed")));
    until(&mut harness, "The device was not there.");
    harness.settle();
    harness.frame();
    harness.click(Role::Button, "Update the players");
    until_called(&client, &mut harness, "players sync");
}

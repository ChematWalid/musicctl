//! A run is one entry, whatever its command line looks like, and can be done again.

use super::features::{answer, recent, until, until_called};
use super::*;
use crate::state::activity::RunState;

const ODD: &str = "ميرا - It's \"C:\\new\" %PATH% 'x'";

/// What the log has of the last job, as Windows and Linux write its command.
fn logged(client: &Fake, harness: &mut Harness<Gui>, command: &str, args: &[&str], error: Value) {
    let number = harness.app.shared.jobs.all()[0].number;
    let mut entry = recent(&number.to_string(), 0.0, command, "What the log calls it", error);
    (entry["origin"], entry["args"]) = ("gui".into(), json!(args));
    client.say(json!({"type": "activity", "entry": entry}));
    draw_until(harness, "the entry", |harness| {
        harness.app.shared.runs().iter().any(|run| run.entry.is_some())
    });
    harness.settle();
}

fn refuse(client: &Fake, line: &str, kind: &str, why: &str, action: &str) {
    let envelope = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": kind, "message": why, "exit_code": 1, "action": action}});
    client.answers.lock().unwrap().insert(0, (line.into(), envelope));
}

#[test]
fn a_run_with_odd_words_is_one_entry_on_both_systems_and_is_done_again() {
    for command in [
        r#"add --playlist=Mix -- 'ميرا - It'"'"'s "C:\new" %PATH% '"'"'x'"'"''"#,
        r#"add --playlist=Mix -- "ميرا - It's \"C:\new\" %PATH% 'x'""#,
    ] {
        let (client, mut harness) = start();
        refuse(&client, "add", "RuntimeError", "Video unavailable", "");
        harness.app.shared.send(Box::new(|model, ui| {
            model.shared.add_song(ui, ODD, "Mix");
        }));
        until_called(&client, &mut harness, "add");
        assert_eq!(client.titles.lock().unwrap().as_slice(), [format!("Add {ODD}")], "the log gets it too");
        logged(
            &client,
            &mut harness,
            command,
            &["add", "--playlist=Mix", "--", ODD],
            "Video unavailable".into(),
        );
        assert_eq!(harness.app.shared.runs().len(), 1, "{command}");
        harness.app.page = Page::Activity;
        until(&mut harness, "Failed");
        harness.settle();
        harness.click(Role::Button, &format!("Try again: Add {ODD}"));
        let again = until_called(&client, &mut harness, "add");
        assert_eq!(again, [format!("add --playlist=Mix -- {ODD}")]);
    }
}

/// The list is still there, and what is missing is noted as the first time.
/// The window is high enough for all runs, as each new one moves the button down.
#[test]
fn a_list_that_failed_is_done_again_and_one_that_worked_leaves_nothing_behind() {
    let (client, mut harness) = start();
    harness.resize(1200, 2000);
    let song = json!({"song": "Mira - Bahr", "why": "No result is it.", "choices": []});
    let partly = json!({"ok": false, "data": {"failed": [song]}, "meta": {"warnings": ["No."]},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, ("batch".into(), partly));
    harness.app.shared.send(Box::new(|model, ui| {
        let songs = json!([{"url": "https://x/y", "artist": "Mira", "title": "Bahr"}]);
        let title = "Download songs into Mix".into();
        model.shared.download_songs(ui, &songs, "Mix", title, |_| {});
    }));
    let line = until_called(&client, &mut harness, "batch").remove(0);
    let file = std::path::PathBuf::from(line.rsplit(' ').next().unwrap());
    assert!(std::fs::read_to_string(&file).unwrap().contains("https://x/y"));
    logged(&client, &mut harness, &line, &line.split(' ').collect::<Vec<_>>(), "1 failed".into());
    harness.app.shared.refusals.list.clear();
    harness.app.page = Page::Activity;
    until(&mut harness, "Try again");
    harness.settle();
    harness.click(Role::Button, "Try again: Download songs into Mix");
    assert_eq!(until_called(&client, &mut harness, "batch"), [line]);
    assert_eq!(harness.app.shared.refusals.list[0].playlist, "Mix");
    let rest = json!({"ok": false, "data": {"failed": [], "left": [{"url": "https://x/z", "playlist": "Mix"}]},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1}, "meta": {"warnings": ["1 song left."]}});
    client.answers.lock().unwrap().insert(0, ("batch".into(), rest));
    harness.click(Role::Button, "Try again: Download songs into Mix");
    until_called(&client, &mut harness, "batch");
    let kept = std::fs::read_to_string(&file).unwrap();
    assert!(kept.contains("https://x/z") && !kept.contains("https://x/y"), "only the rest");
    answer(&client, "batch", json!({"failed": []}));
    harness.click(Role::Button, "Try again: Download songs into Mix");
    until_called(&client, &mut harness, "batch");
    assert!(!file.exists(), "all of it is done");
    assert!(harness.find(Role::Button, "Try again: Download songs into Mix").is_none());

    harness.app.shared.send(Box::new(|model, ui| {
        model.shared.download_songs(ui, &json!([]), "Mix", "Download songs into Mix".into(), |_| {});
    }));
    let line = until_called(&client, &mut harness, "batch").remove(0);
    assert!(!std::path::Path::new(line.rsplit(' ').next().unwrap()).exists());
}

#[test]
fn what_is_normal_at_the_start_is_a_hint_with_a_way_on_and_no_failure() {
    let (client, mut harness) = start();
    let why = "There is nothing to start from yet: play some songs.";
    refuse(&client, "recommend", "NothingYetError", why, "add_songs");
    harness.app.page = Page::Activity;
    let args = vec!["recommend".into(), "--daily".into()];
    harness.app.shared.send(Box::new(|model, ui| model.shared.run(ui, "Make today's playlist", args)));
    until(&mut harness, why);
    harness.settle();
    picture(&harness, "nothing-yet");
    assert!(harness.all(Role::Alert).is_empty(), "nothing is red");
    let run = &harness.app.shared.runs()[0];
    assert_eq!((run.state(), run.has_problems()), (RunState::Done, false));
    harness.click(Role::Button, "Add songs from a folder");
    harness.settle();
    assert_eq!(harness.app.page, Page::Settings);

    harness.click(Role::Link, "Discover");
    harness.settle();
    harness.click(Role::Button, "Find more");
    until(&mut harness, why);
    harness.settle();
    picture(&harness, "nothing-yet-discover");
    assert!(!harness.all(Role::Alert).iter().any(|it| it.name().is_some_and(|name| name.contains(why))));
}
